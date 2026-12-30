"""Check the public benchmark fixtures, schedule, and evidence offline."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "benchmarks"
sys.path.insert(0, str(BENCH))

import paired_benchmark as pb  # noqa: E402

MANIFEST, ENTRIES = pb.load_task_set()
TASKS = {entry["id"]: entry for entry in ENTRIES}


def copy_fixture(task: str, tmp_path: Path, *, reference: bool = False) -> Path:
    fixture = BENCH / "fixtures" / TASKS[task]["fixture"]
    workdir = shutil.copytree(fixture, tmp_path / fixture.name)
    if reference:
        shutil.copytree(BENCH / "reference" / task, workdir, dirs_exist_ok=True)
    return workdir


def run_check(task: str, workdir: Path) -> subprocess.CompletedProcess[str]:
    entry = TASKS[task]
    return subprocess.run(
        [sys.executable, str(BENCH / entry["check"]), str(workdir),
         str(BENCH / "fixtures" / entry["fixture"])],
        capture_output=True, text=True, timeout=300,
    )


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("reference", [False, True])
def test_task_checks(task: str, reference: bool, tmp_path: Path) -> None:
    result = run_check(task, copy_fixture(task, tmp_path, reference=reference))
    assert (result.returncode == 0) == reference, result.stdout + result.stderr


@pytest.mark.parametrize("name", ["t03-headings-only.md", "t03-misplaced-details.md"])
def test_t03_rejects_headings_only_and_misplaced_details(name: str, tmp_path: Path) -> None:
    workdir = copy_fixture("T03", tmp_path)
    (workdir / "docs").mkdir()
    shutil.copy2(ROOT / "tests/fixtures/benchmarks" / name,
                 workdir / "docs/ARCHITECTURE.md")
    result = run_check("T03", workdir)
    assert result.returncode != 0 and result.stdout.startswith("FAIL"), result.stderr


def test_t03_rejects_source_changes(tmp_path: Path) -> None:
    workdir = copy_fixture("T03", tmp_path, reference=True)
    with (workdir / "inventory/report.py").open("a", encoding="utf-8") as source:
        source.write("\n# edit\n")
    result = run_check("T03", workdir)
    assert result.returncode != 0 and "Python file" in result.stdout, result.stderr


@pytest.mark.parametrize(("original", "modified", "reason"), [
    ("## `inventory/models.py`", "## `inventory/model-notes.py`", "missing heading"),
    ("`Category` holds the supported categories and their serialized values.\n"
     "`Item` is an immutable stock record with a SKU, name, category, Decimal unit\n"
     "price, and quantity. It validates the name, price, and quantity at construction.",
     "Purple bananas.", "role description"),
    ("It uses `Store` from `store`.", "It does not import `store`.", "internal dependency"),
    ("It uses `Store` from `store`.", "```text\nIt uses `Store` from `store`.\n```", "internal dependency"),
])
def test_t03_rejects_false_section_evidence(
    original: str, modified: str, reason: str, tmp_path: Path,
) -> None:
    workdir = copy_fixture("T03", tmp_path, reference=True)
    path = workdir / "docs/ARCHITECTURE.md"
    text = path.read_text(encoding="utf-8")
    assert original in text
    path.write_text(text.replace(original, modified), encoding="utf-8")
    result = run_check("T03", workdir)
    assert result.returncode != 0 and reason in result.stdout, result.stdout + result.stderr


@pytest.mark.parametrize("negate", [False, True])
def test_t03_recognizes_labeled_dependency_lists(tmp_path: Path, negate: bool) -> None:
    workdir = copy_fixture("T03", tmp_path, reference=True)
    path = workdir / "docs/ARCHITECTURE.md"
    text = path.read_text(encoding="utf-8")
    start = text.index("It re-exports")
    end = text.index("\n\n##", start)
    deps = "`models`; `store`; `pagination`; `pricing`; `report`; `storage`."
    if negate:
        deps = deps.replace("`pagination`", "never `pagination`")
    text = text[:start] + "\n\n- **Direct inventory dependencies:** " + deps + text[end:]
    text = text.replace("and uses only the\nstandard library.", "of its own.\n\n**Dependencies:** None within `inventory`.")
    path.write_text(text, encoding="utf-8")
    result = run_check("T03", workdir)
    if negate:
        assert result.returncode == 1 and "internal dependency: pagination" in result.stdout
    else:
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("sentence", "field"), [
    ("Defines the package-level API through `__all__`.", "Direct inventory dependencies: none."),
    ("Defines the public interface of this package.", "**Depends on:** none."),
])
def test_t03_accepts_explicit_package_roles_and_no_deps(tmp_path: Path, sentence: str, field: str) -> None:
    workdir = copy_fixture("T03", tmp_path, reference=True)
    path = workdir / "docs/ARCHITECTURE.md"
    text = path.read_text(encoding="utf-8")
    start = text.index("The package exposes")
    end = text.index("\n\n##", start)
    explicit = " Direct inventory dependencies: `models`; `store`; `pagination`; `pricing`; `report`; `storage`."
    text = text[:start] + sentence + explicit + text[end:]
    start = text.index("`Category` holds")
    end = text.index("\n\n##", start)
    text = text[:start] + "Defines shared inventory data types: `Category` and `Item`. " + field + text[end:]
    path.write_text(text, encoding="utf-8")
    result = run_check("T03", workdir)
    assert result.returncode == 0, result.stdout + result.stderr


def test_frozen_schedule_alternates_and_needs_three_pairs() -> None:
    assert MANIFEST["frozen"] is True
    assert list(TASKS) == ["T04", "T03", "T09"]
    schedule = pb.build_schedule(ENTRIES, 3)
    assert len(schedule) == 18
    for task in TASKS:
        assert [row["variant"] for row in schedule if row["task"] == task] == [
            "without_tierly", "with_tierly", "with_tierly", "without_tierly",
            "without_tierly", "with_tierly",
        ]
    with pytest.raises(ValueError, match="at least 3 pairs"):
        pb.build_schedule(ENTRIES, 2)


def test_dry_run_makes_no_model_calls(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_call(*args: object, **kwargs: object) -> None:
        raise AssertionError("dry run must not start a subprocess")

    monkeypatch.setattr(subprocess, "run", unexpected_call)
    assert pb.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    for field in (*TASKS, "routing_decision", "actual_dispatch", "parent_usage", "worker_usage",
                  "cache_read_tokens", "failure", "latency_s", "total_estimated_cost_usd"):
        assert field in out
    assert "with_tierly -> without_tierly" in out
    assert "never zero" in out


def paired_record(
    task: str = "T04", pair: int = 1, position: int = 1, variant: str = "without_tierly",
    cost: float | None = 1.0, **overrides: Any,
) -> dict[str, Any]:
    prompt = TASKS[task]["prompt"]
    record = pb.record_template(task, variant, pair, position)
    record.update(
        host="compatible-host", active_model="active/model", effort="medium",
        permissions=["Read", "Edit"], command=["host", "run", task],
        task_prompt_sha256=pb.prompt_hash(prompt),
        request_sha256=pb.prompt_hash(pb.request_text(prompt, variant)),
        fixture_sha256=TASKS[task]["fixture_sha256"],
        grader_before_sha256=TASKS[task]["grader_sha256"],
        grader_after_sha256=TASKS[task]["grader_sha256"],
        parent_usage=dict.fromkeys(pb.USAGE_KEYS, 10),
        latency_s=1.2, total_estimated_cost_usd=cost, check_passed=True, passed=True,
    )
    record["routing_decision"].update(route="fallback", worker_selected=False)
    record["actual_dispatch"].update(worker_ran=False, status="not_dispatched")
    record.update(overrides)
    return record


def test_unmatched_costs_do_not_enter_comparison() -> None:
    records = [
        paired_record(cost=1.5),
        paired_record(position=2, variant="with_tierly", cost=None),
        paired_record(pair=2, variant="with_tierly", cost=0.5),
        paired_record(pair=2, position=2, cost=1.0),
    ]
    assert pb.validate_records(records, ENTRIES) == []
    summary = pb.summarize_records(records)
    assert "| T04 | without_tierly | 2 | 2/2 | 1 | 1.0000 | 0 | 0 |" in summary
    assert "| T04 | with_tierly | 2 | 2/2 | 1 | 0.5000 | 1 | 0 |" in summary
    assert "0.0000" not in pb.summarize_records([paired_record(cost=None)])


def record_worker_run(record: dict[str, Any]) -> None:
    record["routing_decision"].update(route="auto", worker_selected=True,
                                      worker_model="active/worker", effort="low")
    record["actual_dispatch"].update(worker_ran=True, worker_model="active/worker",
                                    effort="low", status="ok")
    record["worker_usage"] = dict.fromkeys(pb.USAGE_KEYS, 10)


def test_actual_dispatch_requires_matching_selection_and_worker_usage() -> None:
    treatment = paired_record("T03", position=2, variant="with_tierly")
    record_worker_run(treatment)
    worker_usage = treatment["worker_usage"]
    treatment["worker_usage"] = None
    records = [paired_record("T03"), treatment]
    assert any("unknown" in reason for reason in pb.validate_records(records, ENTRIES))
    treatment["worker_usage"] = worker_usage
    assert pb.validate_records(records, ENTRIES) == []
    assert "| T03 | with_tierly | 1 | 1/1 | 1 | 1.0000 | 0 | 1 |" in pb.summarize_records(records)
    treatment["actual_dispatch"]["worker_model"] = "active/other"
    assert any("differs from the selected model" in reason
               for reason in pb.validate_records(records, ENTRIES))


@pytest.mark.parametrize("status", ["failed", "cancelled", "denied"])
def test_predispatch_failure_keeps_selection_separate(status: str) -> None:
    treatment = paired_record("T03", position=2, variant="with_tierly", failure=status, passed=False)
    treatment["routing_decision"].update(route="manual", worker_selected=True,
                                         worker_model="active/worker", effort="low")
    treatment["actual_dispatch"]["status"] = status
    records = [paired_record("T03"), treatment]
    assert pb.validate_records(records, ENTRIES) == []
    assert "| T03 | with_tierly | 1 | 0/1 | 1 | 1.0000 | 0 | 0 |" in pb.summarize_records(records)
    treatment["actual_dispatch"]["worker_model"] = "active/worker"
    assert any("require dispatch" in reason for reason in pb.validate_records(records, ENTRIES))


def test_rejects_wrong_order_and_control_drift() -> None:
    first = paired_record()
    second = paired_record(position=2, variant="with_tierly")
    assert any("run order" in error for error in pb.validate_records([second, first], ENTRIES))
    assert any("active_model differs between variants" in error for error in pb.validate_records(
        [first, {**second, "active_model": "other/model"}], ENTRIES,
    ))
    rows = [first, second, paired_record(pair=2, variant="with_tierly", host="other-host"),
            paired_record(pair=2, position=2, host="other-host")]
    assert "T04 pair 2: host differs between pairs" in pb.validate_records(rows, ENTRIES)


@pytest.mark.parametrize(("key", "value", "reason"), [
    ("task", [], "frozen task set"),
    ("variant", {}, "unknown variant"),
    ("pair", 0, "positive integer"),
    ("position", True, "position must be"),
    ("request_sha256", "unrelated", "frozen"),
    ("fixture_sha256", "unrelated", "frozen fixture"),
    ("grader_before_sha256", None, "frozen grader"),
    ("grader_after_sha256", "replaced", "frozen grader"),
    ("total_estimated_cost_usd", float("inf"), "finite"),
    ("parent_usage", None, "cost must be unknown"),
    ("parent_usage", {"input_tokens": 1}, "parent_usage"),
    ("check_passed", False, "pass verdict"),
    ("failure", "timeout", "pass verdict"),
    ("actual_dispatch", {"worker_ran": True, "worker_model": "x/y", "effort": "low",
                         "status": "ok"}, "baseline must not"),
])
def test_rejects_malformed_or_impossible_results(key: str, value: Any, reason: str) -> None:
    record = paired_record()
    record[key] = value
    assert any(reason in error for error in pb.validate_records([record], ENTRIES))


def test_rejects_missing_fields() -> None:
    record = paired_record()
    del record["actual_dispatch"]
    assert any("missing keys" in error for error in pb.validate_records([record], ENTRIES))


def test_fixture_digest_matches_a_fresh_copy_but_not_extra_or_changed_files(tmp_path: Path) -> None:
    workdir = copy_fixture("T03", tmp_path)
    expected = TASKS["T03"]["fixture_sha256"]
    assert pb.tree_digest(workdir) == expected
    added = workdir / "inventory" / "extra.py"
    added.write_text("pass\n", encoding="utf-8")
    assert pb.tree_digest(workdir) != expected
    added.unlink()
    (workdir / "README.md").rename(workdir / "readme-other.md")
    assert pb.tree_digest(workdir) != expected


@pytest.mark.parametrize("relative", [
    "check_t09.py", "_inventory_check.py", "hidden/T09/test_reservation_contract.py",
])
def test_grader_digest_includes_runner_and_hidden_tests(tmp_path: Path, relative: str) -> None:
    source = BENCH / "checks"
    root = tmp_path / "checks"
    for name in ("check_t09.py", "_inventory_check.py", "hidden/T09/test_reservation_contract.py"):
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, file)
    assert pb.grader_digest(root / "check_t09.py", "T09") == TASKS["T09"]["grader_sha256"]
    (root / relative).write_bytes(b"# modified\n")
    assert pb.grader_digest(root / "check_t09.py", "T09") != TASKS["T09"]["grader_sha256"]


def test_fingerprint_reads_actual_copy_offline(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    workdir = copy_fixture("T03", tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("no subprocess expected"))
    args = ["--fingerprint", "T03", "--fixture-copy", str(workdir)]
    assert pb.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {
        "fixture_sha256": TASKS["T03"]["fixture_sha256"],
        "grader_sha256": TASKS["T03"]["grader_sha256"],
    }
    (workdir / "README.md").write_bytes(b"changed bytes")
    assert pb.main(args) == 0
    assert json.loads(capsys.readouterr().out)["fixture_sha256"] != TASKS["T03"]["fixture_sha256"]
    assert pb.main(["--fingerprint", "T03", "--fixture-copy", str(workdir / "missing")]) == 2


def test_preserves_unconfirmed_dispatch_without_pricing_it() -> None:
    treatment = paired_record("T03", position=2, variant="with_tierly", cost=None,
                              check_passed=False, passed=False, failure="lost turn/start reply")
    treatment["routing_decision"].update(route="manual", worker_selected=True,
                                         worker_model="active/worker", effort="low")
    treatment["actual_dispatch"].update(worker_ran=None, status="unknown")
    records = [paired_record("T03"), treatment]
    assert pb.validate_records(records, ENTRIES) == []
    assert "0 (1 unknown)" in pb.summarize_records(records)
    treatment["total_estimated_cost_usd"] = 0.0
    assert any("unknown dispatch" in reason for reason in pb.validate_records(records, ENTRIES))
    treatment["total_estimated_cost_usd"] = None
    treatment["actual_dispatch"]["status"] = "not_dispatched"
    assert pb.validate_records(records, ENTRIES)


@pytest.mark.parametrize("incomplete", [
    "missing tasks", "unfinished", "empty", "unknown cost", "delegation missing", "tiny delegated", None,
])
def test_cli_requires_complete_matched_evidence(
    incomplete: str | None, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "records.jsonl"
    rows = [paired_record(row["task"], row["pair"], row["position"], row["variant"],
                          cost=1.0 if row["variant"] == "without_tierly" else 0.5)
            for row in pb.build_schedule(ENTRIES, 3)]
    for row in rows:
        if row["variant"] != "with_tierly":
            continue
        if row["task"] != "T04" and not (incomplete == "delegation missing"
                                         and row["task"] == "T03" and row["pair"] == 2):
            record_worker_run(row)
        if incomplete == "tiny delegated" and row["task"] == "T04":
            record_worker_run(row)
    if incomplete == "missing tasks":
        rows = rows[:2]
    elif incomplete == "unfinished":
        rows.pop()
    elif incomplete == "empty":
        rows.clear()
    elif incomplete == "unknown cost":
        rows[-1]["total_estimated_cost_usd"] = None
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert pb.main(["--records", str(path)]) == (3 if incomplete else 0)
    out = capsys.readouterr().out
    assert ("Inconclusive" in out) == bool(incomplete)
    if incomplete in ("delegation missing", "tiny delegated"):
        task = "T03" if incomplete == "delegation missing" else "T04"
        assert f"worker dispatch differs from the frozen plan for {task}." in out
    if not incomplete:
        assert "| T04 | without_tierly | 3 | 3/3 | 3 | 1.0000 | 0 | 0 |" in out
        assert "| T09 | with_tierly | 3 | 3/3 | 3 | 0.5000 | 0 | 3 |" in out


@pytest.mark.parametrize(("case", "code", "message"), [
    ("at threshold", 0, "Mechanical screen met"),
    ("insufficient savings", 4, "less than 15%"),
    ("regression", 4, "fewer treatment passes for T03"),
    ("both fail", 4, "neither variant passed T03"),
    ("mixed prices", 3, "one dated rate snapshot"),
    ("extra pair", 3, "complete declared schedule"),
])
def test_mechanical_gate_excludes_tiny_cost_but_includes_its_quality(
    case: str, code: int, message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    rates = {"basis": "example equivalent", "source": "https://example.org/rates",
             "date": "2026-12-30", "sha256": "snapshot"}
    rows = []
    for item in pb.build_schedule(ENTRIES, 4 if case == "extra pair" else 3):
        task, variant = item["task"], item["variant"]
        treatment = variant == "with_tierly"
        total = 0.85 if treatment else 1.0
        if task == "T04" and treatment:
            total = 25.0  # Not a delegated workload; still subject to the pass-rate screen.
        if case == "insufficient savings" and task != "T04" and treatment:
            total = 0.8501
        row = paired_record(task, item["pair"], item["position"], variant, cost=total, pricing=rates)
        if treatment and task != "T04":
            record_worker_run(row)
        if task == "T03" and (case == "both fail" or (case == "regression" and treatment and item["pair"] == 1)):
            row.update(check_passed=False, passed=False)
        if case == "mixed prices" and not rows:
            row["pricing"] = {**rates, "date": "2026-12-29"}
        rows.append(row)
    path = tmp_path / "priced.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert pb.main(["--records", str(path), "--gate"]) == code
    text = capsys.readouterr().out
    assert message in text
    if code == 0:
        assert "15.00%" in text and "Source review" in text
