#!/usr/bin/env python3
"""Static checks for the Tierly repository.

Tierly ships as a worked example, not as an installable Claude Code plugin. The example
lives under examples/orchestration with plain Markdown files (no YAML frontmatter, no
plugin manifests), so this script checks:

* no installable artifacts were reintroduced (marketplace, plugin.json, SKILL.md);
* the orchestrator and the six agent files exist and agree with reference/tiers.json
  (models, effort, routing card, referenced files, output contracts);
* the non-interference hard rules are still present;
* the tiers data is internally consistent (bands, order, profiles, parallelism).

Standard library only; no network access.

Usage:
    python scripts/validate_repo.py [--root PATH]

Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ORCHESTRATION = Path("examples") / "orchestration"
SKILL_DIR = ORCHESTRATION / "skills" / "tierly"
ORCHESTRATOR = SKILL_DIR / "orchestrator.md"
REFERENCE_DIR = SKILL_DIR / "reference"
TIERS_JSON = REFERENCE_DIR / "tiers.json"
AGENTS_DIR = ORCHESTRATION / "agents"

INTERNAL_MARKER = "Internal to the tierly plugin"

EFFORT_LEVELS = {"low", "medium", "high", "xhigh", "max"}
ALLOWED_MODELS = {"haiku", "sonnet", "opus"}
READ_ONLY_DENY = {"Write", "Edit", "NotebookEdit", "Agent"}
EXPECTED_AGENTS = {"scout", "worker", "builder", "builder-plus", "architect", "watcher"}

# Header bullets that would make an example file installable or give it session-wide
# side effects (BUILD-SPEC N2, N3, N10). Keys are normalized: lowercase, no separators.
BANNED_HEADER_KEYS = {"tools", "permissionmode", "hooks", "mcpservers", "initialprompt"}

ORCHESTRATOR_MAX_LINES = 500
DESCRIPTION_MAX_CHARS = 1536
ORCHESTRATOR_RULE_MARKERS = ["**No probing.**", "**Leave the user's setup alone.**"]

HEADER_LINE = re.compile(r"^#\s+(?P<name>\S+)\s*$")
HEADER_BULLET = re.compile(r"^-\s+(?P<key>[A-Za-z][A-Za-z ._-]*?):\s*(?P<value>.*?)\s*$")
REFERENCE_REF = re.compile(r"reference/([\w.-]+\.(?:md|json))")
ROUTING_CARD_ROW = re.compile(
    r"^\| (?P<id>[^|]+) \| (?P<agent>[^|]+) \| (?P<model>[^|]+) \| "
    r"(?P<effort>[^|]+) \| (?P<band>[^|]+) \| (?P<writes>[^|]+) \|$"
)


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, where: str | Path, message: str) -> None:
        self.errors.append(f"{where}: {message}")


def normalize_key(key: str) -> str:
    return re.sub(r"[\s._-]+", "", key).lower()


def load_json(path: Path, where: str, rep: Report) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        rep.error(where, "file not found")
        return None
    except json.JSONDecodeError as exc:
        rep.error(where, f"invalid JSON: {exc}")
        return None
    if not isinstance(data, dict):
        rep.error(where, "top level must be an object")
        return None
    return data


def parse_header(path: Path, rep: Report) -> tuple[dict[str, str], str] | None:
    """Parse the plain `# name` header and the bullet list directly below it."""
    where = path
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        rep.error(where, "file not found")
        return None
    lines = text.splitlines()
    if not lines:
        rep.error(where, "file is empty")
        return None
    header = HEADER_LINE.match(lines[0])
    if header is None:
        rep.error(where, "must start with a plain '# <name>' header (no YAML frontmatter)")
        return None
    meta: dict[str, str] = {}
    body_start = len(lines)
    for index, line in enumerate(lines[1:], start=1):
        if not line.strip():
            if meta:
                body_start = index + 1
                break
            continue
        bullet = HEADER_BULLET.match(line)
        if bullet is None:
            body_start = index
            break
        key = normalize_key(bullet.group("key"))
        if key in meta:
            rep.error(where, f"duplicate header bullet '{bullet.group('key').strip()}'")
        meta[key] = bullet.group("value")
    meta["name"] = meta.get("name") or header.group("name")
    return meta, "\n".join(lines[body_start:])


def tool_list(value: str | None) -> set[str]:
    if not value:
        return set()
    return {part.strip() for part in value.split(",") if part.strip()}


def check_no_installable_artifacts(root: Path, rep: Report) -> None:
    marketplace = root / ".claude-plugin" / "marketplace.json"
    if marketplace.exists():
        rep.error(".claude-plugin/marketplace.json",
                  "installable marketplace manifest must not be present (Tierly is an example, not a plugin)")
    orchestration_market = root / ORCHESTRATION / ".claude-plugin"
    if orchestration_market.exists():
        rep.error(f"{ORCHESTRATION.as_posix()}/.claude-plugin",
                  "installable plugin directory must not be present")
    examples = root / "examples"
    if examples.is_dir():
        for path in sorted(examples.rglob("plugin.json")):
            rep.error(path.relative_to(root).as_posix(),
                      "installable plugin manifest must not be present")
        for path in sorted(examples.rglob("SKILL.md")):
            rep.error(path.relative_to(root).as_posix(),
                      "installable SKILL.md must not be present; the example uses orchestrator.md")


def check_required_files(root: Path, rep: Report) -> None:
    required = [ORCHESTRATOR, TIERS_JSON] + [AGENTS_DIR / f"{name}.md" for name in sorted(EXPECTED_AGENTS)]
    for rel in required:
        if not (root / rel).is_file():
            rep.error(rel.as_posix(), "file not found")


def check_orchestrator(root: Path, tiers: dict[str, Any] | None, rep: Report) -> None:
    path = root / ORCHESTRATOR
    where = ORCHESTRATOR.as_posix()
    if not path.is_file():
        return
    parsed = parse_header(path, rep)
    if parsed is None:
        return
    meta, body = parsed
    expected_header = "tierly"
    if meta.get("name") != expected_header:
        rep.error(where, f"name '{meta.get('name')}' must be '{expected_header}'")
    description = meta.get("description", "")
    if not description.strip():
        rep.error(where, "description header bullet is required")
    elif len(description) > DESCRIPTION_MAX_CHARS:
        rep.error(where, f"description exceeds {DESCRIPTION_MAX_CHARS} chars")
    if meta.get("model") not in ALLOWED_MODELS:
        rep.error(where, f"model must be one of {sorted(ALLOWED_MODELS)}")
    if meta.get("effort") not in EFFORT_LEVELS:
        rep.error(where, f"effort must be one of {sorted(EFFORT_LEVELS)}")
    if meta.get("disablemodelinvocation") != "true":
        rep.error(where, "disable model invocation bullet must be true (non-interference N1)")
    if tiers is not None:
        expected = tiers.get("orchestrator")
        if isinstance(expected, dict):
            for key in ("model", "effort"):
                if meta.get(key) != str(expected.get(key)):
                    rep.error(where, f"header {key} '{meta.get(key)}' does not match tiers.json")
    lines = path.read_text(encoding="utf-8").count("\n") + 1
    if lines > ORCHESTRATOR_MAX_LINES:
        rep.error(where, f"{lines} lines; keep orchestrator.md under {ORCHESTRATOR_MAX_LINES}")
    for marker in ORCHESTRATOR_RULE_MARKERS:
        if marker not in body:
            rep.error(where, f"hard rule marker missing: {marker}")
    seen = set(REFERENCE_REF.findall(body))
    for ref in sorted(seen):
        if not (root / REFERENCE_DIR / ref).is_file():
            rep.error(where, f"referenced file does not exist: reference/{ref}")
    check_routing_card(root, tiers, rep)


def check_routing_card(root: Path, tiers: dict[str, Any] | None, rep: Report) -> None:
    where = ORCHESTRATOR.as_posix()
    path = root / ORCHESTRATOR
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    start = text.find("## Routing card\n")
    end = text.find("\n## 3. Triage gate\n", start + 1) if start != -1 else -1
    if start == -1 or end == -1:
        rep.error(where, "routing card is missing or not placed before the triage gate")
        return
    if tiers is None:
        return
    rows: dict[str, dict[str, str]] = {}
    for line in text[start:end].splitlines():
        match = ROUTING_CARD_ROW.match(line)
        if match:
            row = match.groupdict()
            rows[row["id"]] = row
    for tier in tiers.get("tiers", []):
        check_routing_card_tier(tier, rows, where, rep)
    watcher = tiers.get("watcher")
    if isinstance(watcher, dict):
        row = rows.get("watcher")
        if row is None:
            rep.error(where, "routing card row 'watcher' is missing")
        else:
            for key in ("agent", "model", "effort"):
                if row[key] != str(watcher.get(key)):
                    rep.error(where, f"routing card row 'watcher' {key} does not match tiers.json")


def check_routing_card_tier(tier: dict[str, Any], rows: dict[str, dict[str, str]],
                            where: str, rep: Report) -> None:
    tid = str(tier.get("id"))
    row = rows.get(tid)
    if row is None:
        rep.error(where, f"routing card row '{tid}' is missing")
        return
    expected = {
        "agent": str(tier.get("agent")),
        "model": str(tier.get("model")),
        "effort": str(tier.get("effort")),
        "band": f"{tier.get('score_min')}-{tier.get('score_max')}",
        "writes": "yes" if tier.get("writes") else "no",
    }
    for key, value in expected.items():
        if row[key] != value:
            rep.error(where, f"routing card row '{tid}' {key} does not match tiers.json")


def check_agents(root: Path, tiers: dict[str, Any] | None, rep: Report) -> dict[str, dict[str, str]]:
    agents_dir = root / AGENTS_DIR
    found: dict[str, dict[str, str]] = {}
    where = AGENTS_DIR.as_posix()
    if not agents_dir.is_dir():
        rep.error(where, "directory not found")
        return found
    roles = agent_roles(tiers)
    for path in sorted(agents_dir.glob("*.md")):
        rel = (AGENTS_DIR / path.name).as_posix()
        parsed = parse_header(path, rep)
        if parsed is None:
            continue
        meta, body = parsed
        name = meta.get("name", "")
        if name != path.stem:
            rep.error(rel, f"name '{name}' must match the file name '{path.stem}'")
        unknown_banned = {key for key in meta if key in BANNED_HEADER_KEYS}
        if unknown_banned:
            rep.error(rel, f"banned header bullets: {sorted(unknown_banned)}")
        if INTERNAL_MARKER not in meta.get("description", ""):
            rep.error(rel, f"description must contain '{INTERNAL_MARKER}' (N4)")
        if meta.get("model") not in ALLOWED_MODELS:
            rep.error(rel, f"model must be one of {sorted(ALLOWED_MODELS)}")
        if meta.get("effort") not in EFFORT_LEVELS:
            rep.error(rel, f"effort must be one of {sorted(EFFORT_LEVELS)}")
        role = roles.get(name)
        if role is not None:
            for key in ("model", "effort"):
                if meta.get(key) != str(role.get(key)):
                    rep.error(rel, f"header {key} '{meta.get(key)}' does not match tiers.json")
        max_turns = meta.get("maxturns", "")
        if not max_turns.isdigit() or int(max_turns) < 1:
            rep.error(rel, "max turns bullet must be a positive integer")
        denied = tool_list(meta.get("disallowedtools"))
        if "Agent" not in denied:
            rep.error(rel, "disallowed tools must include Agent (N10)")
        if name in {"scout", "watcher"} and not READ_ONLY_DENY <= denied:
            rep.error(rel, f"read-only agent must deny {sorted(READ_ONLY_DENY)}")
        marker = "TIERLY-VERDICT" if name == "watcher" else "TIERLY-REPORT"
        if marker not in body:
            rep.error(rel, f"body must define the {marker} output contract")
        found[name] = meta
    missing = EXPECTED_AGENTS - set(found)
    if missing:
        rep.error(where, f"missing agents: {sorted(missing)}")
    return found


def agent_roles(tiers: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Map bare agent name -> tiers.json role entry (tiers plus watcher)."""
    if tiers is None:
        return {}
    roles: dict[str, dict[str, Any]] = {}
    entries = list(tiers.get("tiers", []))
    watcher = tiers.get("watcher")
    if isinstance(watcher, dict):
        entries.append(watcher)
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ref = str(entry.get("agent", ""))
        name = ref.split(":", 1)[1] if ref.startswith("tierly:") else ref
        if name:
            roles[name] = entry
    return roles


def check_tiers(data: dict[str, Any] | None, agents: dict[str, dict[str, str]],
                rep: Report) -> None:
    where = TIERS_JSON.as_posix()
    if data is None:
        return
    tiers = data.get("tiers")
    if not isinstance(tiers, list) or not tiers:
        rep.error(where, "'tiers' must be a non-empty list")
        return
    lo, hi = data.get("score_range", [0, 12])
    expected_min = lo
    ids: list[str] = []
    for tier in sorted(tiers, key=lambda t: t.get("score_min", -1)):
        tid = tier.get("id")
        ids.append(tid)
        if tier.get("score_min") != expected_min:
            rep.error(where, f"tier '{tid}' score bands must be contiguous (expected min {expected_min})")
        if tier.get("score_max", -1) < tier.get("score_min", 0):
            rep.error(where, f"tier '{tid}' has score_max below score_min")
        expected_min = tier.get("score_max", expected_min) + 1
        check_role_matches_agent(tier, agents, where, rep)
        if tier.get("effort") not in EFFORT_LEVELS:
            rep.error(where, f"tier '{tid}' effort invalid")
        if not isinstance(tier.get("cost_index"), (int, float)) or tier["cost_index"] <= 0:
            rep.error(where, f"tier '{tid}' cost_index must be positive")
    if expected_min - 1 != hi:
        rep.error(where, f"score bands must end at {hi}")
    if len(ids) != len(set(ids)):
        rep.error(where, "tier ids must be unique")
    order = data.get("escalation_order")
    if order != ids:
        rep.error(where, f"escalation_order must list every tier once, cheapest first: {ids}")
    scout = next((t for t in tiers if t.get("id") == "scout"), None)
    if scout is None or scout.get("writes") is not False:
        rep.error(where, "scout tier must exist with writes: false")
    watcher = data.get("watcher")
    if not isinstance(watcher, dict):
        rep.error(where, "'watcher' entry missing")
    else:
        check_role_matches_agent(watcher, agents, where, rep)
    profiles = data.get("profiles", {})
    if profiles != {"budget": -2, "balanced": 0, "quality": 2}:
        rep.error(where, "profiles must be exactly budget -2, balanced 0, quality +2")
    escalations = data.get("max_escalations_per_task")
    if isinstance(escalations, bool) or not isinstance(escalations, int) or not 0 <= escalations <= 3:
        rep.error(where, "max_escalations_per_task must be an integer from 0 to 3")
    default_parallel = data.get("default_parallel")
    max_parallel = data.get("max_parallel")
    if (isinstance(default_parallel, bool) or isinstance(max_parallel, bool)
            or not isinstance(default_parallel, int) or not isinstance(max_parallel, int)
            or not 1 <= default_parallel <= max_parallel <= 8):
        rep.error(where, "need 1 <= default_parallel <= max_parallel <= 8")


def check_role_matches_agent(role: dict[str, Any], agents: dict[str, dict[str, str]],
                             where: str, rep: Report) -> None:
    ref = str(role.get("agent", ""))
    prefix = "tierly:"
    if not ref.startswith(prefix):
        rep.error(where, f"agent '{ref}' must be namespaced '{prefix}<name>'")
        return
    name = ref[len(prefix):]
    meta = agents.get(name)
    if meta is None:
        rep.error(where, f"agent file for '{ref}' not found")
        return
    for key in ("model", "effort"):
        if role.get(key) != meta.get(key):
            rep.error(where, f"'{ref}' {key} '{role.get(key)}' != agent header '{meta.get(key)}'")


def validate(root: Path) -> list[str]:
    rep = Report()
    check_no_installable_artifacts(root, rep)
    check_required_files(root, rep)
    tiers = (load_json(root / TIERS_JSON, TIERS_JSON.as_posix(), rep)
             if (root / TIERS_JSON).is_file() else None)
    check_orchestrator(root, tiers, rep)
    agents = check_agents(root, tiers, rep)
    check_tiers(tiers, agents, rep)
    if not (root / "CLAUDE.md").exists():
        rep.error("CLAUDE.md", "repository root CLAUDE.md is required")
    return rep.errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    errors = validate(args.root.resolve())
    if errors:
        print(f"validate_repo: {len(errors)} problem(s)")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("validate_repo: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
