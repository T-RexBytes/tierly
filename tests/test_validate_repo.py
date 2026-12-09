"""Tests for scripts/validate_repo.py: the real repo passes, and each rule catches its violation."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import validate_repo  # noqa: E402

EXAMPLE = Path("examples/orchestration")
SKILL_DIR = EXAMPLE / "skills/tierly"
ORCHESTRATOR = SKILL_DIR / "orchestrator.md"
REFERENCE = SKILL_DIR / "reference"
TIERS = REFERENCE / "tiers.json"
AGENTS = EXAMPLE / "agents"

# Used only when git is unavailable. Everything here can exist in a local sandbox checkout
# and must never be copied into a test repo.
FALLBACK_IGNORE_DIRS = {".git", "__pycache__", ".pytest_cache", ".claude", "node_modules"}
FALLBACK_IGNORE_PATTERNS = (".conductor-pytest-*", ".tierly-pytest-*", "*.jsonl", "skills-lock.json")


def _tracked_files(source: Path) -> list[str]:
    """Repo-relative paths known to git; empty list when git cannot answer."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(source), "ls-files", "-z"],
            capture_output=True, check=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    output = proc.stdout.decode("utf-8", "surrogateescape")
    return [name for name in output.split("\0") if name]


def _walk_files(source: Path) -> list[str]:
    files: list[str] = []
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(source)
        if any(part in FALLBACK_IGNORE_DIRS for part in rel.parts):
            continue
        if any(rel.match(pattern) for pattern in FALLBACK_IGNORE_PATTERNS):
            continue
        files.append(rel.as_posix())
    return files


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A copy of the git-tracked files only, so local sandbox dirs cannot leak into tests."""
    dest = tmp_path / "repo"
    for rel in _tracked_files(REPO) or _walk_files(REPO):
        source = REPO / rel
        if not source.is_file():
            continue  # tracked but deleted in the working tree
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    assert (dest / "CLAUDE.md").is_file(), "fixture copy is incomplete"
    return dest


def replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {path}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def rewrite_tiers(repo: Path, mutate) -> None:
    path = repo / TIERS
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def errors_for(root: Path) -> str:
    return "\n".join(validate_repo.validate(root))


def test_real_repo_passes() -> None:
    assert validate_repo.validate(REPO) == []


def test_main_exit_codes(repo: Path) -> None:
    assert validate_repo.main(["--root", str(repo)]) == 0
    (repo / SKILL_DIR / "SKILL.md").write_text("# tierly\n", encoding="utf-8")
    assert validate_repo.main(["--root", str(repo)]) == 1


@pytest.mark.parametrize(("rel", "expected"), [
    (Path(".claude-plugin/marketplace.json"), "installable marketplace manifest"),
    (Path("examples/orchestration/.claude-plugin/plugin.json"), "installable plugin manifest"),
    (Path("examples/other/.claude-plugin/plugin.json"), "installable plugin manifest"),
    (Path("examples/orchestration/skills/tierly/SKILL.md"), "installable SKILL.md"),
])
def test_installable_artifacts_rejected(repo: Path, rel: Path, expected: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{}", encoding="utf-8")
    message = errors_for(repo)
    assert expected in message
    assert rel.as_posix() in message


@pytest.mark.parametrize("rel", [ORCHESTRATOR, TIERS, AGENTS / "scout.md"])
def test_required_files_missing(repo: Path, rel: Path) -> None:
    (repo / rel).unlink()
    assert f"{rel.as_posix()}: file not found" in errors_for(repo)


def test_orchestrator_must_disable_model_invocation(repo: Path) -> None:
    replace(repo / ORCHESTRATOR, "- Disable model invocation: true", "- Disable model invocation: false")
    assert "disable model invocation bullet must be true" in errors_for(repo)


def test_orchestrator_header_model_must_match_tiers(repo: Path) -> None:
    replace(repo / ORCHESTRATOR, "- Model: opus", "- Model: sonnet")
    assert "header model 'sonnet' does not match tiers.json" in errors_for(repo)


def test_orchestrator_rule_marker_required(repo: Path) -> None:
    replace(repo / ORCHESTRATOR, "**No probing.**", "**Probing.**")
    assert "hard rule marker missing" in errors_for(repo)


def test_orchestrator_line_limit(repo: Path) -> None:
    path = repo / ORCHESTRATOR
    path.write_text(path.read_text(encoding="utf-8") + "\n" * 600, encoding="utf-8")
    assert "keep orchestrator.md under" in errors_for(repo)


def test_orchestrator_reference_file_must_exist(repo: Path) -> None:
    (repo / REFERENCE / "ROUTING.md").unlink()
    assert "referenced file does not exist: reference/ROUTING.md" in errors_for(repo)


def test_routing_card_matches_tiers(repo: Path) -> None:
    assert "routing card" not in errors_for(repo).lower()


def test_routing_card_model_mismatch_rejected(repo: Path) -> None:
    replace(repo / ORCHESTRATOR,
            "| builder | tierly:builder | sonnet | medium | 5-7 | yes |",
            "| builder | tierly:builder | haiku | medium | 5-7 | yes |")
    assert "routing card row 'builder' model does not match tiers.json" in errors_for(repo)


def test_routing_card_band_mismatch_rejected(repo: Path) -> None:
    replace(repo / ORCHESTRATOR,
            "| builder | tierly:builder | sonnet | medium | 5-7 | yes |",
            "| builder | tierly:builder | sonnet | medium | 6-7 | yes |")
    assert "routing card row 'builder' band does not match tiers.json" in errors_for(repo)


def test_routing_card_missing_rejected(repo: Path) -> None:
    path = repo / ORCHESTRATOR
    text = path.read_text(encoding="utf-8")
    start = text.index("## Routing card\n")
    end = text.index("## 3. Triage gate\n", start)
    path.write_text(text[:start] + text[end:], encoding="utf-8")
    assert "routing card is missing" in errors_for(repo)


def test_agent_name_must_match_file(repo: Path) -> None:
    replace(repo / AGENTS / "scout.md", "- Name: scout", "- Name: recon")
    assert "name 'recon' must match the file name 'scout'" in errors_for(repo)


def test_agent_internal_marker(repo: Path) -> None:
    replace(repo / AGENTS / "builder.md",
            "Description: Internal to the tierly plugin.", "Description: Builds things.")
    assert "description must contain" in errors_for(repo)


def test_agent_model_must_match_tiers(repo: Path) -> None:
    replace(repo / AGENTS / "scout.md", "- Model: haiku", "- Model: sonnet")
    assert "header model 'sonnet' does not match tiers.json" in errors_for(repo)


def test_agent_must_deny_agent_tool(repo: Path) -> None:
    replace(repo / AGENTS / "worker.md", "- Disallowed tools: Agent", "- Disallowed tools: NotebookEdit")
    assert "disallowed tools must include Agent" in errors_for(repo)


def test_read_only_agents_cannot_write(repo: Path) -> None:
    replace(repo / AGENTS / "watcher.md",
            "- Disallowed tools: Write, Edit, NotebookEdit, Agent", "- Disallowed tools: Agent")
    assert "read-only agent must deny" in errors_for(repo)


@pytest.mark.parametrize("bullet", [
    "- Tools: Read", "- Permission mode: acceptEdits", "- Hooks: {}", "- mcpServers: []",
])
def test_agent_banned_header_bullets(repo: Path, bullet: str) -> None:
    replace(repo / AGENTS / "scout.md", "- Omit CLAUDE.md: true", f"- Omit CLAUDE.md: true\n{bullet}")
    assert "banned header bullets" in errors_for(repo)


def test_agent_invalid_effort(repo: Path) -> None:
    replace(repo / AGENTS / "scout.md", "- Effort: low", "- Effort: extreme")
    assert "effort must be one of" in errors_for(repo)


def test_agent_max_turns_must_be_positive(repo: Path) -> None:
    replace(repo / AGENTS / "scout.md", "- Max turns: 15", "- Max turns: lots")
    assert "max turns bullet must be a positive integer" in errors_for(repo)


def test_watcher_defines_verdict_contract(repo: Path) -> None:
    path = repo / AGENTS / "watcher.md"
    path.write_text(path.read_text(encoding="utf-8").replace("TIERLY-VERDICT", "VERDICT"),
                    encoding="utf-8")
    assert "TIERLY-VERDICT output contract" in errors_for(repo)


def test_tiers_must_match_agents(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["tiers"][2]["effort"] = "high"
    rewrite_tiers(repo, mutate)
    assert "'tierly:builder' effort" in errors_for(repo)


def test_tiers_bands_contiguous(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["tiers"][1]["score_min"] = 4
    rewrite_tiers(repo, mutate)
    assert "contiguous" in errors_for(repo)


def test_tiers_escalation_order(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["escalation_order"] = list(reversed(data["escalation_order"]))
    rewrite_tiers(repo, mutate)
    assert "escalation_order" in errors_for(repo)


def test_scout_must_be_read_only(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["tiers"][0]["writes"] = True
    rewrite_tiers(repo, mutate)
    assert "scout tier must exist with writes: false" in errors_for(repo)


def test_profiles_must_be_exact(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["profiles"]["budget"] = -1
    rewrite_tiers(repo, mutate)
    assert "profiles must be exactly" in errors_for(repo)


def test_parallel_bounds(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["max_parallel"] = 20
    rewrite_tiers(repo, mutate)
    assert "need 1 <= default_parallel <= max_parallel <= 8" in errors_for(repo)


def test_max_escalations_rejects_bool(repo: Path) -> None:
    def mutate(data: dict) -> None:
        data["max_escalations_per_task"] = True
    rewrite_tiers(repo, mutate)
    assert "max_escalations_per_task must be an integer from 0 to 3" in errors_for(repo)


def test_root_claude_md_required(repo: Path) -> None:
    (repo / "CLAUDE.md").unlink()
    assert "CLAUDE.md: repository root CLAUDE.md is required" in errors_for(repo)
