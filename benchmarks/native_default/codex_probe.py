#!/usr/bin/env python3
"""No-model Codex preflight for the stock-native comparison (Windows preview)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import compare  # noqa: E402
from integrations.windows import run  # noqa: E402

VERSION = "codex-cli 0.180.0"
MODEL = "gpt-6.2-sol"
EFFORT = "low"
AGENT_FEATURES = {"multi_agent", "multi_agent_v2"}
PROFILE = "tierly-stock-probe"


def native_features(host) -> dict:
    # Omitting the page size requests the full feature catalog on this pinned host.
    page = host.ask("experimentalFeature/list", {})
    rows = [row for row in page["data"] if row["name"] in AGENT_FEATURES]
    if page.get("nextCursor") or len(rows) != len(AGENT_FEATURES) or {r["name"] for r in rows} != AGENT_FEATURES:
        raise ValueError("native agent feature catalog incomplete or ambiguous")
    if any(type(row["enabled"]) is not bool for row in rows) or not any(row["enabled"] for row in rows):
        raise ValueError("native agent feature not enabled in the effective host configuration")
    return {row["name"]: row["enabled"] for row in rows}


def inspect_arm(host, work: Path, arm: str) -> dict:
    host.ask("initialize", {"clientInfo": {"name": "tierly-stock-probe", "version": "1"},
                            "capabilities": {"experimentalApi": True}})
    host.send({"method": "initialized"})
    config = host.ask("config/read", {"includeLayers": False, "cwd": str(work)})["config"]
    if config.get("mcp_servers"):
        raise ValueError("benchmark requires a dedicated profile without configured MCP servers")
    features = native_features(host)
    rows = host.ask("skills/list", {"cwds": [str(work)], "forceReload": True})["data"]
    if len(rows) != 1 or Path(rows[0]["cwd"]).resolve() != work or rows[0]["errors"]:
        raise ValueError("host did not return clean project skill discovery")
    skills = [row for row in rows[0]["skills"] if row["name"] == "tierly"]
    expected = arm == "tierly"
    if len(skills) != int(expected) or (expected and (skills[0]["enabled"] is not True
            or Path(skills[0]["path"]).resolve() != work / ".agents/skills/tierly/SKILL.md")):
        raise ValueError("stock and Tierly discovery conditions were not isolated")
    thread = host.ask("thread/start", {"cwd": str(work), "model": MODEL, "modelProvider": "openai",
                      "config": {"model_reasoning_effort": EFFORT}, "ephemeral": True,
                      "approvalPolicy": "never", "permissions": PROFILE, "useSearchMcp": False,
                      "allowProviderModelFallback": False})
    info = thread["thread"]
    isolated = thread.get("isolatedDynamicTools")
    if (thread["model"] != MODEL or thread.get("reasoningEffort") != EFFORT
            or thread.get("approvalPolicy") != "never" or (isolated is not None and isolated is not False)
            or (thread.get("activePermissionProfile") or {}).get("id") != PROFILE
            or thread.get("instructionSources") != [] or info.get("ephemeral") is not True
            or len(info.get("environments") or []) != 1 or Path(thread["cwd"]).resolve() != work):
        raise ValueError("host did not confirm a clean, non-isolated ephemeral stock thread")
    account = host.ask("account/read", {"refreshToken": False})["account"]
    return {"arm": arm, "native_agent_features": features, "tierly_discovered": expected,
            "subscription_present": bool(account and account.get("type") == "chatgpt")}


def dedicated_home(path: Path) -> Path:
    path = path.absolute()
    for part in (path, *path.parents):
        info = part.lstat()
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("study profile must not traverse a link or junction")
    resolved = path.resolve(strict=True)
    default = (Path.home() / ".codex").resolve()
    repo = HERE.parents[1].resolve()
    if (not resolved.is_dir() or any(resolved == restricted or resolved in restricted.parents
            or restricted in resolved.parents for restricted in (default, repo))):
        raise ValueError("choose a dedicated study profile outside the repository and personal Codex home")
    return resolved


def probe(exe, scratch: Path, study_home=None):
    _, entries = compare.paired.load_task_set()
    entry = next(row for row in entries if row["id"] == "T03")
    fixture = compare.paired.BENCH_DIR / "fixtures" / entry["fixture"]
    arms = []
    for arm in compare.ARMS:
        root = scratch / arm
        work = shutil.copytree(fixture, root / "fixture").resolve()
        home = study_home or root / "home"
        if study_home is None:
            home.mkdir()
        if compare.paired.tree_digest(work) != entry["fixture_sha256"]:
            raise ValueError("probe copy did not match frozen T03 fixture")
        if arm == "tierly":
            for name in run.SKILL_FILES:
                target = work / ".agents/skills/tierly" / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(run.SKILL_DIR / name, target)
        before = compare.paired.tree_entries(work)
        host = run.Host(exe, work, profiles=run.native_profile(PROFILE, {work: "read"}),
                        control_home=home, default_profile=PROFILE, preserve_native_agents=True)
        try:
            arms.append(inspect_arm(host, work, arm))
        finally:
            host.close()
        if compare.paired.tree_entries(work) != before:
            raise ValueError("preflight changed fixture bytes or paths")
    if any(arm["native_agent_features"] != arms[0]["native_agent_features"] for arm in arms[1:]):
        raise ValueError("effective native agent features differed by arm")
    blockers = ["child_usage_exclusivity_unverified", "native_edit_and_child_permissions_unqualified"]
    if not all(arm["subscription_present"] for arm in arms):
        blockers.insert(0, "dedicated_subscription_profile_not_authenticated")
    return {"host": VERSION, "status": "no_model_probe_passed", "model_turns": 0, "fixture_unchanged": True,
            "profile": "fresh_empty" if study_home is None else "operator_supplied_dedicated", "arms": arms,
            "live_ready": False, "live_blockers": blockers}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study-home", type=Path, help="explicitly use an existing dedicated Codex profile instead of empty homes")
    args = parser.parse_args(argv)
    exe = shutil.which("codex.exe") if sys.platform == "win32" else None
    if not exe:
        print("Requires Windows and Codex CLI 0.180.0.", file=sys.stderr)
        return 2
    try:
        version = subprocess.run([exe, "--version"], check=True, capture_output=True, text=True, timeout=10)
        if version.stdout.strip() != VERSION:
            raise ValueError("unsupported Codex CLI version")
        home = dedicated_home(args.study_home) if args.study_home is not None else None
        with tempfile.TemporaryDirectory(prefix="tierly-stock-probe-") as scratch:
            result = probe(exe, Path(scratch), home)
    except ValueError as exc:
        print(f"Preflight failed closed: {exc}", file=sys.stderr)
        return 3
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, RuntimeError):
        print("Preflight failed closed: native evidence was unavailable.", file=sys.stderr)
        return 3
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
