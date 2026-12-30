from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from benchmarks.native_default import compare


@pytest.fixture(scope="module")
def plan():
    return compare.build_plan(blocks=6)


def test_plan_covers_all_tasks_and_balances_orders(plan):
    assert len(plan) == 54
    for task in compare.TASKS:
        rows = [row for row in plan if row["task"] == task]
        assert len({row["base_sha256"] for row in rows}) == 1
        assert len({row["fixture_sha256"] for row in rows}) == 1
        assert len({row["grader_sha256"] for row in rows}) == 1
        assert set(Counter((row["arm"], row["position"]) for row in rows).values()) == {2}
        orders = {tuple(row["arm"] for row in rows if row["block"] == block) for block in range(1, 7)}
        assert len(orders) == 6
        by_arm = {row["arm"]: row["request"] for row in rows}
        base = by_arm["stock_natural"]
        assert by_arm["stock_explicit"] == f"{base}\n\n{compare.EXPLICIT}"
        assert by_arm["tierly"] == "Use Tierly: " + base
        assert all(compare.paired.prompt_hash(row["request"]) == row["request_sha256"] for row in rows)


def test_stock_native_workers_are_counted_without_tierly(plan):
    rows = list(compare.synthetic(plan))
    out = compare.report(rows, plan)
    assert out["source"] == "synthetic" and out["trust"] == "simulation" and out["complete_schedule"]
    for task in ("T03", "T09"):
        baseline = out["by_task"][task]["stock_natural"]
        assert baseline["dispatch"] == {"observed": 6, "none": 0, "unknown": 0}
        assert baseline["mean_tokens"] == 240 and baseline["worker_efforts"] == {"low": 6}
        assert baseline["mean_estimated_usd"] is None
    assert out["by_task"]["T04"]["stock_natural"]["dispatch"]["none"] == 6
    failed = out["by_task"]["T09"]["stock_explicit"]
    assert failed["observed"] == 6 and failed["passes"] == 0 and failed["usage_covered"] == 0
    assert failed["mean_tokens"] is None


@pytest.mark.parametrize("corruption", ["capability_denied", "control_drift", "grader_drift", "wrong_hash", "wrong_order", "different_model", "different_effort",
                                        "duplicate_turn_across_runs", "repeated_turn_in_run", "bad_parent", "cycle",
                                        "cached_gt_input", "duplicate_run", "mixed_evidence", "missing_root",
                                        "invalid_index", "fake_quality"])
def test_incompatible_evidence_fails_closed(plan, corruption):
    local_plan = [row for row in plan if row["task"] == "T03"]
    rows = list(compare.synthetic(local_plan))
    if corruption == "capability_denied":
        rows[0]["controls"]["native_delegation"] = False
    elif corruption == "control_drift":
        rows[1]["controls"]["effective_settings_sha256"] = "1" * 64
    elif corruption == "grader_drift":
        rows[0]["grader_after_sha256"] = "1" * 64
    elif corruption == "wrong_hash":
        rows[0]["request_sha256"] = rows[2]["request_sha256"]
    elif corruption == "wrong_order":
        rows[0], rows[1] = rows[1], rows[0]
    elif corruption == "different_model":
        rows[0]["turns"][0]["model"] = "other"
    elif corruption == "different_effort":
        rows[0]["turns"][0]["effort"] = "high"
    elif corruption == "duplicate_turn_across_runs":
        rows[1]["turns"][1]["id"] = rows[0]["turns"][1]["id"]
    elif corruption == "repeated_turn_in_run":
        rows[0]["turns"].append(deepcopy(rows[0]["turns"][1]))
    elif corruption == "bad_parent":
        rows[0]["turns"][1]["parent"] = "missing"
    elif corruption == "cycle":
        child = rows[0]["turns"][1]
        child["parent"] = child["id"]
    elif corruption == "cached_gt_input":
        rows[0]["turns"][1]["usage"]["cache_read_tokens"] = 1000
    elif corruption == "duplicate_run":
        rows[1] = rows[0]
    elif corruption == "mixed_evidence":
        rows[1]["source"] = "native"
    elif corruption == "missing_root":
        rows[0]["turns"] = []
    elif corruption == "invalid_index":
        rows[0]["block"] = True
    else:
        rows[0]["quality"]["check_passed"] = 1
    with pytest.raises(ValueError):
        compare.report(rows, local_plan)


def test_unknown_usage_pre_dispatch_failure_and_partial_coverage():
    plan = compare.build_plan(("T03",), 2)
    rows = list(compare.synthetic(plan))[:4]
    rows[0].update(worker_visibility="unknown", turns=[], run_status="unknown")
    rows[0]["quality"].update(check_passed=None, critical_regression=None, handoff_score=None)
    rows[1].update(turns=[], run_status="not_started")
    rows[1]["quality"]["check_passed"] = False
    rows[2]["accounting"] = "unknown"
    result = compare.report(rows, plan)
    assert not result["complete_schedule"]
    task = result["by_task"]["T03"]
    assert task["stock_natural"]["dispatch"]["unknown"] == 1
    assert task["stock_explicit"]["run_statuses"]["not_started"] == 1
    assert task["stock_explicit"]["usage_covered"] == 2
    assert task["stock_explicit"]["passes"] == 1
    assert task["tierly"]["usage_covered"] == 0
    for arm in ("tierly", "stock_natural"):
        assert task[arm]["mean_tokens"] is None


@pytest.fixture
def prices():
    return {"basis": compare.PRICING, "date": "2026-12-30", "source": "https://example.com/prices",
            "short_context_limit": 500, "models": {
                "example/active": {"input": 10, "cached_input": 1, "output": 12},
                "example/worker": {"input": 1, "cached_input": .1, "output": 2},
            }}


def test_prices_account_for_all_models_and_failed_runs(prices):
    plan = compare.build_plan(("T03",), 2)
    rows = list(compare.synthetic(plan))
    rows[0]["quality"]["check_passed"] = False
    summary = compare.report(rows, plan, prices)
    plain = summary["by_task"]["T03"]["stock_natural"]
    assert plain["mean_estimated_usd"] == pytest.approx(.00151)
    assert plain["estimated_usd_per_pass"] == pytest.approx(.00302)
    assert summary["pricing_sha256"] and summary["pricing_date"] == "2026-12-30"


@pytest.mark.parametrize("condition", ["missing_model", "cache_write", "too_long", "unknown_regression"])
def test_cost_and_quality_do_not_make_unsupported_assumptions(prices, condition):
    plan = compare.build_plan(("T03",))
    rows = list(compare.synthetic(plan))
    if condition == "missing_model":
        del prices["models"]["example/worker"]
    elif condition == "cache_write":
        rows[0]["turns"][0]["usage"]["cache_write_tokens"] = 1
    elif condition == "too_long":
        prices["short_context_limit"] = 100
    else:
        rows[0]["quality"]["critical_regression"] = None
    plain = compare.report(rows, plan, prices)["by_task"]["T03"]["stock_natural"]
    if condition == "unknown_regression":
        assert plain["priced"] == 1 and plain["passes"] == 0 and plain["estimated_usd_per_pass"] is None
    else:
        assert plain["usage_covered"] == 1 and plain["priced"] == 0 and plain["mean_estimated_usd"] is None


def test_cli_from_fresh_directory(tmp_path):
    command = [sys.executable, str(Path(compare.__file__).resolve()), "--task", "T03"]
    scheduled = subprocess.run([*command, "plan"], capture_output=True, check=True, cwd=tmp_path, timeout=15)
    assert json.loads(scheduled.stdout)["live_runs"] == 0
    synthetic = subprocess.run([*command, "report", "--synthetic"], capture_output=True, check=True, cwd=tmp_path, timeout=15)
    assert json.loads(synthetic.stdout)["source"] == "synthetic"
    path = tmp_path / "record.jsonl"
    plan = compare.build_plan(("T03",))
    path.write_text(json.dumps(next(compare.synthetic(plan))), encoding="utf-8")
    partial = subprocess.run([*command, "report", "--records", str(path)], capture_output=True, cwd=tmp_path, timeout=15)
    assert partial.returncode == 3 and json.loads(partial.stdout)["observed"] == 1
    path.write_text('{"task":"T03","task":"T04"}', encoding="utf-8")
    bad = subprocess.run([*command, "report", "--records", str(path)], capture_output=True, cwd=tmp_path, timeout=15)
    assert bad.returncode == 2 and b"duplicate" in bad.stderr and not bad.stdout
