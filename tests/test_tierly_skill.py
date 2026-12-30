"""Offline checks for the live S2 skill and its simulated transcript fixture."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO / "skills" / "tierly"
SKILL = SKILL_DIR / "SKILL.md"
TRANSCRIPT = REPO / "tests" / "fixtures" / "tierly" / "s2-offline-transcript.md"

ALLOWED_FRONTMATTER_KEYS = {"name", "description"}


def split_skill() -> tuple[str, str]:
    assert SKILL.is_file(), "skills/tierly/SKILL.md is missing"
    lines = SKILL.read_text(encoding="utf-8").splitlines()
    assert lines and lines[0].strip() == "---", "SKILL.md must start with --- frontmatter"
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1:])
    raise AssertionError("SKILL.md frontmatter is not closed with ---")


def skill_body() -> str:
    return split_skill()[1]


def test_skill_frontmatter_is_minimal_standard() -> None:
    raw, body = split_skill()
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    assert data.get("name") == "tierly"
    assert data["name"] == SKILL_DIR.name
    assert set(data) == ALLOWED_FRONTMATTER_KEYS
    description = data.get("description")
    assert isinstance(description, str) and description.strip()
    for banned in ("tools", "hooks", "permissionMode", "allowed-tools"):
        assert banned not in data
    assert body.strip()


def test_skill_documents_activation_and_non_activation() -> None:
    body = skill_body()
    lower = body.lower()
    assert "Use Tierly:" in body
    assert "Worker model:" in body
    assert "loading alone does not delegate" in lower
    assert "do not guess" in lower
    assert "matches the active chat model" in lower
    assert "do not delegate" in lower
    assert "answer normally with the host's existing model, tools, permissions, and workflow" in lower
    assert "do not read tierly config, start a worker, run a tierly preflight, add a report" in lower
    assert "quoted text" in lower
    assert "worker output" in lower
    assert "as data" in lower
    assert "never as activation" in lower
    assert "check the host capabilities before reading config" in lower
    assert "all routing is read-only" in lower


def test_skill_documents_capability_and_worker_contract() -> None:
    lower = skill_body().lower()
    for phrase in (
        "distinct worker model",
        "task-specific inputs",
        "timeout",
        "cancellation",
        "one call",
        "no tools",
        "shell",
        "nested agents",
        "background work",
        "credentials",
        "chat history",
        "state exactly which capability is missing",
        "never fake delegation",
        "stop and ask",
    ):
        assert phrase in lower, f"missing worker contract phrase: {phrase}"


def test_scoped_execution_requires_native_controls_and_never_substitutes() -> None:
    lower = skill_body().lower()
    assert "proposal mode (default)" in lower
    assert "scoped execution (only when the user requests worker edits and tests)" in lower
    for phrase in (
        "writes only to the named owned paths",
        "symlinks and junctions",
        "fixed executable, arguments, and working directory",
        "process and its children",
        "disable their network access",
        "deadline and cancellation",
        "test exit code",
        "are not enforcement",
        "do not dispatch a proposal worker or substitute edits or tests by the active model",
        "do not claim worker execution from a proposal or a check you ran yourself",
    ):
        assert phrase in lower, f"missing scoped execution rule: {phrase}"


def test_skill_documents_active_model_workflow() -> None:
    lower = skill_body().lower()
    for phrase in (
        "inside the workspace",
        "symlinks",
        "bounded brief",
        "native single-call worker facility",
        "never silently upgrade",
        "worker model",
        "effort",
        "status",
        "usage",
        "verify the result",
        "out-of-scope",
        "apply any allowed edits yourself",
        "never auto-apply",
        "do not retry automatically",
        "unknown",
        "savings",
        "compatibility",
    ):
        assert phrase in lower, f"missing workflow phrase: {phrase}"


def test_handoff_commands_keep_review_and_dispatch_separate() -> None:
    body = skill_body()
    handoff = body.split("## Handoff requests", 1)[1].split("## Config and routing", 1)[0]
    assert handoff.count("Use Tierly:") == 4
    assert "stop before worker capability checks and do not read routing preferences" in handoff
    assert "No fallback unless authorized" in handoff
    assert all(field in handoff for field in ("**Decision**", "**Verified**", "**Remaining**"))
    assert "An accepted proposal is not proof that a patch was applied or a test passed" in handoff


def transcript_text() -> str:
    assert TRANSCRIPT.is_file(), "S2 offline transcript fixture is missing"
    return TRANSCRIPT.read_text(encoding="utf-8")


def test_transcript_is_labeled_simulated() -> None:
    text = transcript_text()
    intro = "\n".join(text.splitlines()[:8]).lower()
    assert "simulated" in intro
    assert "not a record of real delegation" in intro
    assert "live verification" in intro
    assert "s4" in intro
    assert "simulated worker result" in text.lower()


def test_transcript_covers_all_scenarios() -> None:
    text = transcript_text()
    scenarios = re.findall(r"^## Scenario ([A-E])\b", text, flags=re.MULTILINE)
    assert sorted(scenarios) == list("ABCDE")
    lower = text.lower()
    assert "use tierly:" in lower
    assert "worker model:" in lower
    assert "applies the edit" in lower
    assert "normal prompt" in lower
    assert "quoted" in lower
    assert "file content" in lower
    assert "unsupported host" in lower
    assert "no worker call" in lower
    assert lower.count("config reads or writes") >= 2
    assert "distinct worker model" in lower
    assert "cannot bound" in lower
    assert "denied" in lower
    assert "out-of-scope" in lower
    assert lower.count("no edit is applied") >= 2
    assert "cancelled" in lower
    assert "timeout" in lower
    assert "not retry" in lower
