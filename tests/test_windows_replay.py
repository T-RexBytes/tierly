"""Offline tests for the exact frozen scope and bounded native action requests."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
sys.path.insert(0, str(BENCH))
import windows_evidence as collector  # noqa: E402
import windows_replay as replay  # noqa: E402
import windows_run as live  # noqa: E402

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
        return {"exitCode": 0, "stdout": "PASS\n", "stderr": ""}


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


@pytest.mark.parametrize("task,variant", [(task, variant) for task in TASKS for variant in replay.paired.VARIANTS])
def test_matched_turn_tools_and_attributed_receipts(tmp_path, monkeypatch, task, variant):
    entry = TASKS[task]
    case = replay.Case(tmp_path, entry)
    actions = replay.ScopedActions(None, case)
    actions.exec = Commands(actions)
    delegated = live.is_delegated(task, variant)
    worker = "cheap/model" if delegated else None
    turns = []

    def turn(host, model, effort, cwd, tools, inputs, callback, deadline, evidence, **kwargs):
        turns.append(model)
        assert effort == live.EFFORT and kwargs["permission_profile"] == "tierly-model"
        evidence.update(dispatched=True, terminal_status="completed", model=model, effort=effort,
                        thread_id=model, turn_id="turn-" + model,
                        usage={key: 10 for key in live.USAGE_FIELDS.values()})
        if model == "active/model":
            assert inputs[0]["text"] == replay.paired.request_text(entry["prompt"], variant)
            assert any(part["type"] == "skill" for part in inputs) == (variant == "with_tierly")
            if delegated:
                assert [tool["name"] for tool in tools] == ["delegate_scoped"]
                assert "did not" not in callback("delegate_scoped", {"brief": "Do the fixed task."})
                return
        else:
            assert delegated and model == worker
            assert not any(part["type"] == "skill" for part in inputs)
        assert tools[0]["inputSchema"]["properties"]["path"]["enum"] == list(case.scope.owned)
        for name in case.scope.owned:
            content = (BENCH / "reference" / task / name).read_bytes().decode("utf-8")
            callback("edit_owned", {"path": name, "content": content})
        assert callback("run_check", {}) == "Approved check passed."

    monkeypatch.setattr(live.native, "turn", turn)
    evidence = {"case": case, "worker_selected": delegated, "grader_after_sha256": case.grader_sha}
    live.run_case(actions, entry, variant, "active/model", worker, time.monotonic() + 10, evidence)
    args = argparse.Namespace(pair=1, variant=variant, master="active/model", worker=worker)
    record = live.benchmark_record(entry, args, "native", evidence, 2.0, ["windows_run", task])
    assert record["passed"] and record["total_estimated_cost_usd"] is None
    assert record["actual_dispatch"]["worker_ran"] is delegated
    assert record["parent_usage"]["cache_read_tokens"] == 10
    assert (record["worker_usage"] is not None) is delegated
    assert turns == ([args.master, worker] if delegated else [args.master])
    assert {event["actor"] for event in actions.events} == ({"worker"} if delegated else {"master"})
    errors = replay.paired.validate_records([record], ENTRIES)
    assert errors == ([] if variant == "without_tierly" else [f"{task} pair 1: run order must be without_tierly then with_tierly"])


def test_completed_worker_check_failure_does_not_abort_master_accounting(tmp_path, monkeypatch):
    entry = TASKS["T03"]
    case = replay.Case(tmp_path, entry)
    actions = replay.ScopedActions(None, case)
    commands = Commands(actions)
    actions.exec = lambda *a, **k: ({"exitCode": 1, "stdout": "FAIL: grader-only detail", "stderr": ""}
                                     if a[3] == "check" else commands(*a, **k))
    evidence = {"case": case, "worker_selected": True, "grader_after_sha256": case.grader_sha}

    def turn(host, model, effort, cwd, tools, inputs, callback, deadline, role, **kwargs):
        if model == "active/model":
            output = callback("delegate_scoped", {"brief": "Document the modules."})
            assert "did not pass" in output and "grader-only detail" not in output
        else:
            content = (BENCH / "reference/T03/docs/ARCHITECTURE.md").read_bytes().decode("utf-8")
            callback("edit_owned", {"path": "docs/ARCHITECTURE.md", "content": content})
            assert "did not pass" in callback("run_check", {})
        role.update(dispatched=True, terminal_status="completed", model=model, effort=effort,
                    thread_id=model, turn_id=model + "-turn",
                    usage={key: 1 for key in live.USAGE_FIELDS.values()})

    monkeypatch.setattr(live.native, "turn", turn)
    with pytest.raises(ValueError, match="run did not complete") as failure:
        live.run_case(actions, entry, "with_tierly", "active/model", "cheap/model", time.monotonic() + 10, evidence)
    evidence["failure"] = str(failure.value)
    assert evidence["master"]["terminal_status"] == evidence["worker"]["terminal_status"] == "completed"
    args = argparse.Namespace(pair=2, variant="with_tierly", master="active/model", worker="cheap/model")
    row = live.benchmark_record(entry, args, "native", evidence, 5.0, ["windows_run"])
    assert row["actual_dispatch"]["status"] == "failed"
    assert not row["passed"] and row["parent_usage"]["input_tokens"] == 1


def test_missing_worker_start_is_retained_without_assuming_zero(tmp_path):
    entry = TASKS["T03"]
    case = replay.Case(tmp_path, entry)
    args = argparse.Namespace(pair=2, variant="with_tierly", master="active/model", worker="cheap/model")
    evidence = {"case": case, "worker_selected": True, "failure": "start reply missing",
                "worker": {"dispatched": None, "model": "cheap/model", "effort": "low"},
                "grader_after_sha256": case.grader_sha}
    result = live.benchmark_record(entry, args, "native", evidence, 3.0, ["windows_run", "T03"])
    assert result["actual_dispatch"] == {"worker_ran": None, "worker_model": None, "effort": None, "status": "unknown"}
    assert result["worker_usage"] is None and result["total_estimated_cost_usd"] is None
    assert replay.paired.validate_records([result], ENTRIES) == []


PRICES = {"basis": collector.BASIS, "source": "https://example.org/rates", "date": "2026-12-30",
          "short_context_limit": 1000, "models": {
              "active/model": {"input": 2, "cached_input": 0.1, "output": 10},
              "cheap/model": {"input": 0.1, "cached_input": 0.01, "output": 0.5},
          }}


def write_evidence(root: Path, record: dict, host: dict) -> None:
    host["record_sha256"] = replay.paired.prompt_hash(json.dumps(record, sort_keys=True))
    (root / "record.json").write_text(json.dumps(record), encoding="utf-8")
    (root / "host.json").write_text(json.dumps(host), encoding="utf-8")


def recorded_t03(root: Path, variant: str, *, shared_identity: bool = False) -> None:
    root.mkdir()
    entry = TASKS["T03"]
    case = replay.Case(root, entry)
    actions = replay.ScopedActions(None, case)
    actions.exec = Commands(actions)
    deadline = time.monotonic() + 10
    owned = "docs/ARCHITECTURE.md"
    actions.edit(owned, (BENCH / "reference/T03" / owned).read_bytes().decode("utf-8"), deadline)
    output = actions.grade(deadline)
    delegated = variant == "with_tierly"
    sequence = 2 if delegated else 1
    for event in actions.events:
        event["actor"] = "worker" if delegated else "master"

    def turn(model):
        identity = f"{model}-{1 if shared_identity else sequence}"
        return {"dispatched": True, "model": model, "effort": live.EFFORT, "thread_id": identity,
                "turn_id": identity + "-turn", "terminal_status": "completed",
                "usage": {"inputTokens": 1000, "cachedInputTokens": 500, "outputTokens": 100,
                          "cacheWriteInputTokens": 0}}

    worker = "cheap/model" if delegated else None
    host = {"case": case, "started_ns": sequence, "worker_selected": delegated, "check_passed": True,
            "grader_after_sha256": case.grader_sha, "actions": actions.events, "grader_output": output,
            "master": turn("active/model"), "worker": turn(worker) if worker else {"dispatched": False},
            "worker_scope_passed": delegated}
    args = argparse.Namespace(pair=1, variant=variant, master="active/model", worker=worker)
    record = live.benchmark_record(entry, args, "native", host, 3.0, ["windows_run"])
    del host["case"]
    write_evidence(root, record, host)


def test_reconcile_uses_both_turns_once_and_binds_scope_receipts(tmp_path):
    baseline, treatment = tmp_path / "base", tmp_path / "tierly"
    recorded_t03(baseline, "without_tierly")
    recorded_t03(treatment, "with_tierly")
    rows = collector.reconcile([baseline, treatment], PRICES, ENTRIES)
    assert [r["total_estimated_cost_usd"] for r in rows] == pytest.approx([0.00205, 0.002155])
    assert rows[0]["pricing"] == rows[1]["pricing"]
    (treatment / "scratch/workspace/docs/ARCHITECTURE.md").write_bytes(b"stale after the check")
    with pytest.raises(ValueError, match="no longer match"):
        collector.reconcile([baseline, treatment], PRICES, ENTRIES)


def test_reconcile_refuses_duplicate_turn_charges(tmp_path):
    baseline, treatment = tmp_path / "base", tmp_path / "tierly"
    recorded_t03(baseline, "without_tierly", shared_identity=True)
    recorded_t03(treatment, "with_tierly", shared_identity=True)
    with pytest.raises(ValueError, match="duplicate host turn identity"):
        collector.reconcile([baseline, treatment], PRICES, ENTRIES)


@pytest.mark.parametrize("overrides", [{"cache_write_tokens": 1}, {"cache_read_tokens": 1001},
                                       {"input_tokens": 1001}, {"output_tokens": None}])
def test_unpriced_turn_usage_never_prices_as_zero(overrides):
    usage = {"input_tokens": 1000, "output_tokens": 10, "cache_read_tokens": 500, "cache_write_tokens": 0}
    usage.update(overrides)
    assert collector.price(usage, "active/model", PRICES) is None


def test_guarded_price_retains_incomplete_turn_as_unknown(tmp_path):
    baseline = tmp_path / "base"
    recorded_t03(baseline, "without_tierly")
    record = collector.read_object(baseline / "record.json")
    host = collector.read_object(baseline / "host.json")
    host["master"]["terminal_status"] = "interrupted"
    record.update(failure="observed token stop threshold exceeded", passed=False)
    host["failure"] = record["failure"]
    write_evidence(baseline, record, host)
    row, = collector.reconcile([baseline], PRICES, ENTRIES)
    assert not row["passed"] and row["check_passed"]
    assert row["total_estimated_cost_usd"] is None