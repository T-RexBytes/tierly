#!/usr/bin/env python3
"""Dry-run planner and record checker for the host-agnostic paired benchmark.

This script never launches a model or a host. It freezes the task list, prints an
alternating run order for equal paired controls, and validates/summarizes JSONL
records collected with any compatible host integration.

Usage:
    python benchmarks/paired_benchmark.py --dry-run
    python benchmarks/paired_benchmark.py --dry-run --pairs 4
    python benchmarks/paired_benchmark.py --records results.jsonl
"""

from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
import stat
import sys
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
TASK_SET_PATH = BENCH_DIR / "paired_tasks.json"
VARIANTS = ("without_tierly", "with_tierly")
MIN_PAIRS = 3
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
ROUTING_KEYS = ("route", "worker_selected", "worker_model", "effort", "fallback_reason")
DISPATCH_KEYS = ("worker_ran", "worker_model", "effort", "status")
CONTROL_KEYS = ("host", "active_model", "effort", "permissions", "task_prompt_sha256")
REQUIRED_KEYS = (
    "task", "variant", "pair", "position", "host", "active_model", "effort",
    "permissions", "command", "task_prompt_sha256", "request_sha256", "routing_decision",
    "actual_dispatch", "parent_usage", "worker_usage", "failure", "latency_s",
    "total_estimated_cost_usd", "check_passed", "passed",
    "fixture_sha256", "grader_before_sha256", "grader_after_sha256",
)


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def request_text(task_prompt: str, variant: str) -> str:
    return f"Use Tierly: {task_prompt}" if variant == "with_tierly" else task_prompt


def _plain_mode(path: Path) -> int:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"benchmark inputs must not be links or reparse points: {path}")
    return info.st_mode


def _file_digest(path: Path) -> str:
    if not stat.S_ISREG(_plain_mode(path)):
        raise ValueError(f"benchmark input is not an ordinary file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_entries(root: Path, directory: Path) -> dict[str, str]:
    if not stat.S_ISDIR(_plain_mode(directory)):
        raise ValueError(f"benchmark input is not a directory: {directory}")
    entries: dict[str, str] = {}
    for path in directory.iterdir():
        relative = path.relative_to(root).as_posix()
        if stat.S_ISDIR(_plain_mode(path)):
            entries[relative + "/"] = "directory"
            entries.update(_tree_entries(root, path))
        else:
            entries[relative] = _file_digest(path)
    return entries


def _entries_digest(entries: dict[str, str]) -> str:
    return prompt_hash(json.dumps(entries, sort_keys=True, separators=(",", ":")))


def tree_entries(root: Path) -> dict[str, str]:
    """Snapshot ordinary files and directories without traversing links."""
    return _tree_entries(root, root)


def tree_digest(root: Path) -> str:
    """Identify the exact fresh fixture, including additions and relative path changes."""
    return _entries_digest(tree_entries(root))


def grader_digest(check: Path, task: str) -> str:
    """Identify the frozen check and its repo-owned runner and hidden inputs."""
    root = check.parent
    if not stat.S_ISDIR(_plain_mode(root)):
        raise ValueError(f"grader directory is not an ordinary directory: {root}")
    helper = root / "_inventory_check.py"
    entries = {check.name: _file_digest(check), helper.name: _file_digest(helper)}
    if task in ("T04", "T09"):
        hidden = root / "hidden"
        if not stat.S_ISDIR(_plain_mode(hidden)):
            raise ValueError(f"hidden grader inputs must be a directory: {hidden}")
        entries.update(_tree_entries(root, hidden / task))
    return _entries_digest(entries)


def load_task_set(path: Path = TASK_SET_PATH) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load the frozen task set and verify its existing fixtures and checks."""
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read frozen task set {path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("frozen") is not True:
        raise ValueError("paired task set must be a frozen JSON object")
    entries = manifest.get("tasks")
    if not isinstance(entries, list) or not entries:
        raise ValueError("paired task set must contain a non-empty tasks list")
    pairs = manifest.get("pairs_per_task", MIN_PAIRS)
    if isinstance(pairs, bool) or not isinstance(pairs, int) or pairs < MIN_PAIRS:
        raise ValueError(f"pairs_per_task must be an integer of at least {MIN_PAIRS}")

    seen: set[str] = set()
    frozen: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each frozen task entry must be an object")
        task_id = entry.get("id")
        if not isinstance(task_id, str) or not task_id or task_id in seen:
            raise ValueError(f"invalid or duplicate frozen task id: {task_id!r}")
        seen.add(task_id)
        task_files = list((BENCH_DIR / "tasks").glob(f"{task_id}-*.json"))
        if len(task_files) != 1:
            raise ValueError(f"expected exactly one frozen task file for {task_id}")
        task_file = task_files[0]
        try:
            task = json.loads(task_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read frozen task {task_file}: {exc}") from exc
        if not isinstance(task, dict) or not _nonblank(task.get("prompt")):
            raise ValueError(f"frozen task {task_id} needs a task prompt")
        fixture = BENCH_DIR / "fixtures" / str(task.get("fixture", ""))
        check = BENCH_DIR / str(task.get("check", ""))
        if not fixture.is_dir():
            raise ValueError(f"frozen task {task_id} fixture is missing: {fixture}")
        if not check.is_file():
            raise ValueError(f"frozen task {task_id} check is missing: {check}")
        if not isinstance(entry.get("role"), str) or not entry["role"].strip():
            raise ValueError(f"frozen task {task_id} needs a role")
        if not isinstance(entry.get("expected"), str) or not entry["expected"].strip():
            raise ValueError(f"frozen task {task_id} needs an expected result")
        try:
            fixture_id = tree_digest(fixture)
            grader_id = grader_digest(check, task_id)
        except OSError as exc:
            raise ValueError(f"cannot read frozen benchmark inputs for {task_id}: {exc}") from exc
        frozen.append({
            **entry,
            "fixture_sha256": fixture_id,
            "grader_sha256": grader_id,
            "fixture": task["fixture"],
            "check": task["check"],
            "title": task.get("title", task_id),
            "prompt": task["prompt"],
        })
    return manifest, frozen


def variant_order(pair: int) -> tuple[str, str]:
    """Return the alternating variant order for a pair (odd: without first)."""
    if pair < 1:
        raise ValueError("pair must be at least 1")
    return VARIANTS if pair % 2 else tuple(reversed(VARIANTS))


def build_schedule(entries: list[dict[str, Any]], pairs: int) -> list[dict[str, Any]]:
    """Return a deterministic task-major schedule with alternating pair order."""
    if pairs < MIN_PAIRS:
        raise ValueError(f"at least {MIN_PAIRS} pairs per task are required for the gate")
    schedule: list[dict[str, Any]] = []
    run = 0
    for entry in entries:
        for pair in range(1, pairs + 1):
            order = variant_order(pair)
            for position, variant in enumerate(order, start=1):
                run += 1
                schedule.append({
                    "run": run,
                    "task": entry["id"],
                    "pair": pair,
                    "position": position,
                    "variant": variant,
                    "order": order,
                })
    return schedule


def record_template(task: str, variant: str, pair: int, position: int) -> dict[str, Any]:
    """Return a blank record showing the required separate fields."""
    return {
        "task": task,
        "variant": variant,
        "pair": pair,
        "position": position,
        "host": None,
        "active_model": None,
        "effort": None,
        "permissions": None,
        "command": None,
        "task_prompt_sha256": None,
        "request_sha256": None,
        "fixture_sha256": None,
        "grader_before_sha256": None,
        "grader_after_sha256": None,
        "routing_decision": {
            "route": None,
            "worker_selected": None,
            "worker_model": None,
            "effort": None,
            "fallback_reason": None,
        },
        "actual_dispatch": {
            "worker_ran": None,
            "worker_model": None,
            "effort": None,
            "status": None,
        },
        "parent_usage": {key: None for key in USAGE_KEYS},
        "worker_usage": None,
        "failure": None,
        "latency_s": None,
        "total_estimated_cost_usd": None,
        "check_passed": None,
        "passed": None,
    }


def dry_run_text(manifest: dict[str, Any], entries: list[dict[str, Any]],
                 schedule: list[dict[str, Any]]) -> str:
    """Format the frozen plan and record contract for a dry run."""
    lines = [
        "Paired benchmark dry run (no model calls, no required harness)",
        f"Frozen task set: {TASK_SET_PATH.relative_to(BENCH_DIR.parent).as_posix()}",
        "Note: " + str(manifest.get("note", "")),
        "",
        "Frozen tasks:",
    ]
    for entry in entries:
        lines.extend([
            f"- {entry['id']} [{entry['role']}] {entry['title']}",
            f"  fixture: benchmarks/fixtures/{entry['fixture']}",
            f"  check: benchmarks/{entry['check']}",
            f"  fixture_sha256: {entry['fixture_sha256']}",
            f"  grader_sha256: {entry['grader_sha256']}",
            f"  expected: {entry['expected']}",
            f"  task_prompt_sha256: {prompt_hash(entry['prompt'])}",
            f"  with_tierly request_sha256: {prompt_hash(request_text(entry['prompt'], 'with_tierly'))}",
        ])
    lines.extend([
        "",
        "Equal controls per pair: host, active model, effort, permissions, and task.",
        "Send the task verbatim on the baseline. Add 'Use Tierly: ' only on the treatment.",
        "Record the actual command and result; a routing decision is not proof of dispatch.",
        "",
        "Alternating run order:",
    ])
    for item in schedule:
        first, second = item["order"]
        lines.append(
            f"[run {item['run']}] {item['task']} pair {item['pair']} "
            f"position {item['position']}/2 {item['variant']} "
            f"(pair order: {first} -> {second})"
        )
    lines.extend([
        "",
        "JSONL record contract (one object per run):",
        json.dumps(record_template("TASK", "VARIANT", 1, 1), indent=2),
        "",
        "Required: routing_decision and actual_dispatch are separate objects; parent_usage",
        "and worker_usage include cache token fields; failure and latency_s are always",
        "present; missing usage or pricing is null (unknown), never zero.",
        "Validate and summarize collected records offline with:",
        "  python benchmarks/paired_benchmark.py --records results.jsonl",
    ])
    return "\n".join(lines)


def _is_nonnegative_number(value: Any) -> bool:
    return type(value) in (int, float) and 0 <= value <= sys.float_info.max


def _nonblank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_usage(value: Any) -> bool:
    if value is None:
        return True
    if not isinstance(value, dict) or set(value) != set(USAGE_KEYS):
        return False
    return all(
        token is None or (
            isinstance(token, int) and not isinstance(token, bool) and token >= 0
        )
        for token in value.values()
    )


def _check_dispatch(record: dict[str, Any]) -> str | None:
    routing = record["routing_decision"]
    if not isinstance(routing, dict) or not all(key in routing for key in ROUTING_KEYS):
        return "routing_decision has missing fields"
    if not isinstance(routing["worker_selected"], bool):
        return "routing_decision.worker_selected must be boolean"
    dispatch = record["actual_dispatch"]
    if not isinstance(dispatch, dict) or not all(key in dispatch for key in DISPATCH_KEYS):
        return "actual_dispatch has missing fields"
    ran, status = dispatch["worker_ran"], dispatch["status"]
    if ran is None and status == "unknown":
        if record["variant"] != "with_tierly" or not routing["worker_selected"]:
            return "unknown dispatch requires a treatment worker selection"
        if record["failure"] is None or any(value is not None for value in (
            dispatch["worker_model"], dispatch["effort"], record["worker_usage"],
            record["total_estimated_cost_usd"],
        )):
            return "unknown dispatch must retain a failure with unknown worker details and cost"
        return None
    if not isinstance(ran, bool):
        return "actual_dispatch.worker_ran must be boolean except for unknown dispatch"
    if status not in ("ok", "not_dispatched", "failed", "cancelled", "denied"):
        return "invalid actual_dispatch.status"
    if (status == "ok" and not ran) or (status == "not_dispatched" and ran):
        return "actual_dispatch status contradicts worker_ran"
    if record["variant"] == "without_tierly" and (ran or routing["worker_selected"]
            or status != "not_dispatched" or record["worker_usage"] is not None):
        return "baseline must not select or dispatch a worker"
    if ran and (not routing["worker_selected"] or not _nonblank(dispatch["worker_model"])
                or dispatch["worker_model"] == record["active_model"]
                or not _nonblank(dispatch["effort"])):
        return "worker dispatch needs a selection, a distinct model, and an effort"
    if ran and (dispatch["worker_model"] != routing["worker_model"]
                or dispatch["effort"] != routing["effort"]):
        return "worker dispatch differs from the selected model or effort"
    if not ran and any(value is not None for value in (
        dispatch["worker_model"], dispatch["effort"], record["worker_usage"],
    )):
        return "actual worker details require dispatch"
    if status in ("failed", "cancelled", "denied") and record["failure"] is None:
        return "unsuccessful worker dispatch must record a failure"
    return None


def _check_record(record: dict[str, Any], tasks: dict[str, dict[str, Any]]) -> list[str]:
    if not isinstance(record, dict):
        return ["must be a JSON object"]
    missing = [key for key in REQUIRED_KEYS if key not in record]
    if missing:
        return [f"missing keys {missing}"]
    task, variant, pair, position = (record[key] for key in ("task", "variant", "pair", "position"))
    if not isinstance(task, str) or task not in tasks:
        return [f"task {task!r} is not in the frozen task set"]
    if variant not in VARIANTS:
        return [f"unknown variant {variant!r}"]
    if type(pair) is not int or pair < 1:
        return ["pair must be a positive integer"]
    if type(position) is not int or position not in (1, 2):
        return ["position must be 1 or 2"]
    errors = []
    for key in ("host", "active_model", "effort"):
        if not _nonblank(record[key]):
            errors.append(f"{key} must be a non-empty string")
    permissions, command = record["permissions"], record["command"]
    if not isinstance(permissions, list) or not all(_nonblank(item) for item in permissions):
        errors.append("permissions must list the allowed tools")
    if not (_nonblank(command) or (isinstance(command, list) and command
                                  and all(isinstance(arg, str) for arg in command))):
        errors.append("command must be a non-empty string or argument list")
    entry = tasks[task]
    prompt = entry["prompt"]
    for key, expected in (("task_prompt_sha256", prompt_hash(prompt)),
                          ("request_sha256", prompt_hash(request_text(prompt, variant)))):
        if record[key] != expected:
            errors.append(f"{key} does not match the frozen {variant} request")
    if record["fixture_sha256"] != entry["fixture_sha256"]:
        errors.append("fixture_sha256 does not match the frozen fixture")
    for key in ("grader_before_sha256", "grader_after_sha256"):
        if record[key] != entry["grader_sha256"]:
            errors.append(f"{key} does not match the frozen grader")
    dispatch_error = _check_dispatch(record)
    if dispatch_error:
        errors.append(dispatch_error)
    failure = record["failure"]
    if failure is not None and not _nonblank(failure):
        errors.append("failure must be null or a non-empty string")
    for key in ("latency_s", "total_estimated_cost_usd"):
        if record[key] is not None and not _is_nonnegative_number(record[key]):
            errors.append(f"{key} must be null or finite and non-negative")
    for key in ("parent_usage", "worker_usage"):
        if not _is_usage(record[key]):
            errors.append(f"{key} must be null or include {list(USAGE_KEYS)}")
    if record["total_estimated_cost_usd"] is not None and not errors:
        relevant = [record["parent_usage"]]
        if record["actual_dispatch"]["worker_ran"]:
            relevant.append(record["worker_usage"])
        if any(usage is None or None in usage.values() for usage in relevant):
            errors.append("total cost must be unknown when usage is unknown")
    check_passed, passed = record["check_passed"], record["passed"]
    if not isinstance(check_passed, bool) or not isinstance(passed, bool):
        errors.append("check_passed and passed must be boolean")
    elif passed != (check_passed and failure is None):
        errors.append("pass verdict contradicts the fixture check or run failure")
    return errors


def validate_records(
    records: list[dict[str, Any]], entries: list[dict[str, Any]],
) -> list[str]:
    """Reject invalid records or pair order; coverage_gaps checks completeness."""
    tasks = {entry["id"]: entry for entry in entries}
    errors: list[str] = []
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for index, record in enumerate(records, start=1):
        invalid = _check_record(record, tasks)
        errors.extend(f"record {index}: {reason}" for reason in invalid)
        if not invalid:
            groups.setdefault((record["task"], record["pair"]), []).append(record)
    first_by_task: dict[str, dict[str, Any]] = {}
    for (task, pair), rows in sorted(groups.items()):
        label = f"{task} pair {pair}"
        order = variant_order(pair)
        positions = [(row["position"], row["variant"]) for row in rows]
        if positions != list(enumerate(order, start=1))[:len(rows)]:
            errors.append(f"{label}: run order must be {order[0]} then {order[1]}")
        first = first_by_task.setdefault(task, rows[0])
        for key in CONTROL_KEYS:
            if rows[0][key] != first[key]:
                errors.append(f"{label}: {key} differs between pairs")
            if len(rows) == 2 and rows[0][key] != rows[1][key]:
                errors.append(f"{label}: {key} differs between variants")
    return errors


def coverage_gaps(records: list[dict[str, Any]], task_ids: set[str], pairs: int) -> list[str]:
    """Report missing tasks, skipped pair numbers, and unfinished pairs."""
    groups: dict[str, dict[int, int]] = {task: {} for task in task_ids}
    for row in records:
        counts = groups[row["task"]]
        counts[row["pair"]] = counts.get(row["pair"], 0) + 1
    return [task for task, counts in sorted(groups.items()) if len(counts) < pairs
            or any(number != index or counts[number] != 2
                   for index, number in enumerate(sorted(counts), start=1))]


def summarize_records(records: list[dict[str, Any]]) -> str:
    """Show per-task outcomes and compare costs only on matched known-cost pairs."""
    costs: dict[tuple[str, int], list[float]] = {}
    for row in records:
        cost = row["total_estimated_cost_usd"]
        if cost is not None:
            costs.setdefault((row["task"], row["pair"]), []).append(cost)
    lines = [
        "| Task | Variant | Runs | Passes | Matched cost pairs | Mean matched cost (USD) "
        "| Unknown costs | Worker calls |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for task in sorted({row["task"] for row in records}):
        for variant in VARIANTS:
            rows = [row for row in records if row["task"] == task and row["variant"] == variant]
            passed = sum(row["passed"] for row in rows)
            worker_calls = sum(row["actual_dispatch"]["worker_ran"] is True for row in rows)
            unknown_dispatch = sum(row["actual_dispatch"]["worker_ran"] is None for row in rows)
            calls = f"{worker_calls} ({unknown_dispatch} unknown)" if unknown_dispatch else str(worker_calls)
            unknown = sum(row["total_estimated_cost_usd"] is None for row in rows)
            matched = [row["total_estimated_cost_usd"] for row in rows
                       if len(costs.get((task, row["pair"]), [])) == 2]
            mean = f"{sum(cost / len(matched) for cost in matched):.4f}" if matched else "unknown"
            lines.append(f"| {task} | {variant} | {len(rows)} | {passed}/{len(rows)} "
                         f"| {len(matched)} | {mean} | {unknown} | {calls} |")
    lines.append("\nUnmatched costs are not used for comparison; unknown is not counted as zero.")
    return "\n".join(lines)


def mechanical_gate(records: list[dict[str, Any]], entries: list[dict[str, Any]], pairs: int) -> tuple[int, str]:
    """Screen a complete, already validated study; never issue a release verdict."""
    keys = ("task", "pair", "variant", "position")
    order = [tuple(row[key] for key in keys) for row in build_schedule(entries, pairs)]
    if [tuple(row[key] for key in keys) for row in records] != order:
        return 3, "Inconclusive: records do not match the complete declared schedule in order."
    pricing = records[0].get("pricing")
    if (not isinstance(pricing, dict) or not all(_nonblank(pricing.get(key))
                                                 for key in ("basis", "date", "source", "sha256"))
            or any(row.get("pricing") != pricing for row in records)):
        return 3, "Inconclusive: the mechanical screen requires one dated rate snapshot for all runs."
    before, after = VARIANTS
    delegated = {entry["id"] for entry in entries if entry["role"] != "tiny"}
    passes = {task["id"]: dict.fromkeys(VARIANTS, 0) for task in entries}
    costs = dict.fromkeys(VARIANTS, Decimal(0))
    for row in records:
        task, variant = row["task"], row["variant"]
        cost = row["total_estimated_cost_usd"]
        if cost is None:
            return 3, "Inconclusive: at least one run has unknown cost."
        passes[task][variant] += row["passed"]
        if task in delegated:
            costs[variant] += Decimal(str(cost))
    if costs[before] <= 0:
        return 3, "Inconclusive: delegated baseline cost is not positive."
    savings = (1 - costs[after] / costs[before]) * 100
    lines = [f"Delegated workloads: {savings:.2f}% lower mean total estimated cost.",
             "Tiny tasks are excluded from the savings calculation, not the quality screen."]
    regressed = [task for task, counts in passes.items() if counts[after] < counts[before]]
    no_passes = [task for task, counts in passes.items() if counts[before] == counts[after] == 0]
    if regressed:
        lines.append("Failed quality screen: fewer treatment passes for " + ", ".join(regressed) + ".")
    if no_passes:
        lines.append("Failed quality screen: neither variant passed " + ", ".join(no_passes) + ".")
    if savings < 15:
        lines.append("Failed cost screen: less than 15% lower estimated cost.")
    if regressed or no_passes or savings < 15:
        return 4, "\n".join(lines)
    lines.append("Mechanical screen met. Source review and critical-regression review are still required.")
    return 0, "\n".join(lines)


def load_records(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL record file."""
    records: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"cannot read records {path}: {exc}") from exc
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no}: invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"{path}:{line_no}: record must be a JSON object")
        records.append(data)
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan or validate the paired benchmark offline.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="print frozen tasks, alternating run order, and record schema")
    mode.add_argument("--records", type=Path, help="validate and summarize a collected JSONL record file")
    mode.add_argument("--fingerprint", metavar="TASK", help="hash the frozen grader for the given task")
    parser.add_argument("--fixture-copy", type=Path,
                        help="with --fingerprint, also hash the actual fresh fixture copy")
    parser.add_argument("--pairs", type=int, default=None,
                        help=f"pairs per task (default from manifest, min {MIN_PAIRS})")
    parser.add_argument("--gate", action="store_true", help="with --records, screen full-study cost and check outcomes")
    args = parser.parse_args(argv)
    if args.gate and args.records is None:
        parser.error("--gate requires --records")
    if args.fixture_copy is not None and args.fingerprint is None:
        parser.error("--fixture-copy requires --fingerprint")
    if args.pairs is not None and args.fingerprint is not None:
        parser.error("--pairs does not apply to --fingerprint")

    try:
        manifest, entries = load_task_set()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.fingerprint is not None:
        entry = next((entry for entry in entries if entry["id"] == args.fingerprint), None)
        if entry is None:
            parser.error("--fingerprint needs a frozen task ID")
        result = {"grader_sha256": entry["grader_sha256"]}
        if args.fixture_copy is not None:
            try:
                result["fixture_sha256"] = tree_digest(args.fixture_copy)
            except (OSError, ValueError) as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
        print(json.dumps(result))
        return 0

    pairs = args.pairs if args.pairs is not None else manifest.get("pairs_per_task", MIN_PAIRS)
    if pairs < MIN_PAIRS:
        parser.error(f"at least {MIN_PAIRS} pairs per task are required for the gate")
    if args.records is not None:
        try:
            records = load_records(args.records)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        errors = validate_records(records, entries)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        gaps = coverage_gaps(records, {entry["id"] for entry in entries}, pairs)
        unknown = any(row["total_estimated_cost_usd"] is None for row in records)
        tiny = {entry["id"] for entry in entries if entry["role"] == "tiny"}
        route_gaps = sorted({row["task"] for row in records if row["variant"] == "with_tierly"
                             and row["actual_dispatch"]["worker_ran"] != (row["task"] not in tiny)})
        if gaps:
            print(f"Inconclusive: incomplete coverage for {', '.join(gaps)}.\n")
        if unknown:
            print("Inconclusive for savings: one or more run costs are unknown.\n")
        if route_gaps:
            print(f"Inconclusive for savings: worker dispatch differs from the frozen plan for "
                  f"{', '.join(route_gaps)}.\n")
        print(summarize_records(records))
        if gaps or unknown or route_gaps:
            return 3
        if args.gate:
            code, verdict = mechanical_gate(records, entries, pairs)
            print("\n" + verdict)
            return code
        return 0

    try:
        schedule = build_schedule(entries, pairs)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(dry_run_text(manifest, entries, schedule))
    return 0


if __name__ == "__main__":
    sys.exit(main())
