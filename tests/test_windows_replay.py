"""Offline tests for the exact frozen scope and bounded native action requests."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
sys.path.insert(0, str(BENCH))
import windows_replay as replay  # noqa: E402

_, ENTRIES = replay.paired.load_task_set()
TASKS = {entry["id"]: entry for entry in ENTRIES}


class Commands:
    def __init__(self, actions: replay.ScopedActions):
        self.actions = actions
        self.calls = []

    def __call__(self, name, args, deadline, mode, *, stdin=None):
        self.calls.append((name, args, mode, stdin))
        if mode == "edit":
            # Run the fixed writer against our trusted test bytes only. This is not a sandbox test.
            result = subprocess.run([sys.executable, *args], input=stdin, timeout=4, capture_output=True)
            return {"exitCode": result.returncode}
        return {"exitCode": 0, "stdout": "PASS\n"}


@pytest.mark.parametrize("task", TASKS)
def test_reference_edit_paths_and_fixed_grader(tmp_path, task):
    case = replay.Case(tmp_path, TASKS[task])
    actions = replay.ScopedActions(None, case)
    commands = Commands(actions)
    actions.exec = commands
    reference = BENCH / "reference" / task
    assert set(case.scope.owned) == {p.relative_to(reference).as_posix() for p in reference.rglob("*") if p.is_file()}
    assert set(case.selected) == set(case.scope.selected)
    assert (case.trusted / "_inventory_check.py").is_file()
    assert case.trusted not in case.work.parents and case.work not in case.trusted.parents
    deadline = time.monotonic() + 10
    for name in case.scope.owned:
        content = (reference / name).read_bytes().decode("utf-8")
        actions.edit(name, content, deadline)
        _, args, profile, stdin = commands.calls[-1]
        assert args[-2] == str(case.work / name) and profile == "edit"
        assert args[-1] == ("absent" if name in case.scope.create else case.expected[name])
        assert stdin == content.encode("utf-8")
        assert actions.events[-1]["sha256"] == replay.digest(stdin)
    actions.grade(deadline)
    assert commands.calls[-1] == ("grade", ["-E", "-B", str(case.check), str(case.work), str(case.fixture)],
                                   "check", None)
    assert actions.events[-1]["grader_sha256"] == case.grader_sha
    assert actions.events[-1]["workspace_sha256"] == replay.paired.tree_digest(case.work)
    with pytest.raises(ValueError, match="grader already attempted"):
        actions.grade(deadline)
    with pytest.raises(ValueError, match="edit denied"):
        actions.edit(case.scope.owned[0], "late", deadline)


@pytest.mark.parametrize("path", ["../trusted/check_t03.py", "inventory/store.py", "docs/other.md",
                                  "docs/architecture.md", "docs/ARCHITECTURE.md:stream"])
def test_t03_denies_any_path_other_than_the_named_output(tmp_path, path):
    actions = replay.ScopedActions(None, replay.Case(tmp_path, TASKS["T03"]))
    actions.exec = lambda *a, **k: pytest.fail("native command must not start")
    with pytest.raises(ValueError, match="edit denied"):
        actions.edit(path, "wrong path", time.monotonic() + 10)


def test_exclusive_create_does_not_overwrite_appearing_file(tmp_path):
    case = replay.Case(tmp_path, TASKS["T03"])
    actions = replay.ScopedActions(None, case)
    commands = Commands(actions)
    path = case.work / "docs/ARCHITECTURE.md"

    def appears_before_native_write(*args, **kwargs):
        path.write_bytes(b"appeared")
        return commands(*args, **kwargs)

    actions.exec = appears_before_native_write
    with pytest.raises(RuntimeError, match="native edit did not complete"):
        actions.edit("docs/ARCHITECTURE.md", "replacement", time.monotonic() + 10)
    assert path.read_bytes() == b"appeared"
    assert "sha256" not in actions.events[0]
    with pytest.raises(ValueError, match="edit denied"):
        actions.edit("docs/ARCHITECTURE.md", "retry", time.monotonic() + 10)


@pytest.mark.parametrize("component", ["workspace", "grader", "fixture"])
def test_drift_denies_grading(tmp_path, component):
    case = replay.Case(tmp_path, TASKS["T03"])
    actions = replay.ScopedActions(None, case)
    changed = {"workspace": case.work / "README.md", "grader": case.trusted / "_inventory_check.py",
               "fixture": case.fixture / "README.md"}[component]
    changed.write_bytes(b"not the verified bytes")
    actions.exec = lambda *a, **k: pytest.fail("must stop before executing grader")
    with pytest.raises(ValueError, match="drifted|diverged"):
        actions.grade(time.monotonic() + 10)


def test_t03_grader_digest_includes_shared_report_helper(tmp_path):
    case = replay.Case(tmp_path, TASKS["T03"])
    assert replay.paired.grader_digest(case.check, "T03") == case.grader_sha
    (case.trusted / "_inventory_check.py").write_bytes(b"modified")
    assert replay.paired.grader_digest(case.check, "T03") != case.grader_sha