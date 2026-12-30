#!/usr/bin/env python3
"""Plan and inspect a stock-native vs Tierly study. Never launches models."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
import statistics
import sys
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paired_benchmark as paired  # noqa: E402

SCHEMA = "tierly.native-default/v1"
ARMS = ("stock_natural", "stock_explicit", "tierly")
TASKS = ("T04", "T03", "T09")
EXPLICIT = "If useful, delegate one bounded portion using the harness's native agents, then review the result."
PRICING = "standard-short-api-equivalent"
CONTROLS = {"host", "host_version", "active_model", "active_effort", "effective_settings_sha256", "native_delegation"}
TURN = {"id", "parent", "model", "effort", "status", "usage"}
ROW = {"schema", "source", "task", "block", "position", "arm", "base_sha256", "request_sha256", "fixture_sha256",
       "grader_sha256", "grader_after_sha256", "controls", "worker_visibility", "accounting", "run_status", "turns",
       "quality", "wall_seconds"}
STATUSES = ("completed", "failed", "cancelled", "unknown")
HEX = re.compile(r"[0-9a-f]{64}\Z")
MAX_RECORD_FILE = 10_000_000


def need(ok, message):
    if not ok:
        raise ValueError(message)


def fields(value, keys, label):
    need(type(value) is dict and value.keys() == set(keys), f"invalid {label} fields")


def label(value):
    return type(value) is str and 0 < len(value) <= 128 and value.isascii() and all(32 <= ord(c) < 127 for c in value) and bool(value.strip())


def bounded_int(value, low, high):
    return type(value) is int and low <= value <= high


def nullable_bool(value):
    return type(value) is bool or value is None


def finite(value, *, positive=False):
    return type(value) in (int, float) and (0 < value <= 1e12 if positive else 0 <= value <= 1e12)


def object_once(pairs):
    data = {}
    for key, value in pairs:
        need(key not in data, "duplicate JSON key")
        data[key] = value
    return data


def decode(text):
    return json.loads(text, object_pairs_hook=object_once)


def read_file(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_RECORD_FILE + 1)
    need(len(data) <= MAX_RECORD_FILE, "study input exceeds size limit")
    return data.decode("utf-8-sig")


def build_plan(tasks=TASKS, blocks=1):
    need(bounded_int(blocks, 1, 24), "blocks must be between 1 and 24")
    _, entries = paired.load_task_set()
    need({entry["id"] for entry in entries} == set(TASKS), "unexpected frozen task set")
    selected = {entry["id"]: entry for entry in entries}
    # Three rotations balance positions; three reverse rotations balance predecessor order too.
    natural, explicit, skill = ARMS
    orders = ((natural, explicit, skill), (explicit, skill, natural), (skill, natural, explicit),
              (skill, explicit, natural), (natural, skill, explicit), (explicit, natural, skill))
    plan = []
    for task in tasks:
        entry = selected[task]
        base = entry["prompt"]
        requests = {natural: base, explicit: f"{base}\n\n{EXPLICIT}", skill: f"Use Tierly: {base}"}
        for block in range(1, blocks + 1):
            for position, arm in enumerate(orders[(block - 1) % len(orders)], 1):
                request = requests[arm]
                plan.append({"schema": SCHEMA, "task": task, "block": block, "position": position, "arm": arm,
                             "base_sha256": paired.prompt_hash(base), "request_sha256": paired.prompt_hash(request),
                             "fixture_sha256": entry["fixture_sha256"], "grader_sha256": entry["grader_sha256"],
                             "request": request})
    return plan


def validate_usage(usage):
    if usage is None:
        return
    fields(usage, paired.USAGE_KEYS, "usage")
    need(all(value is None or bounded_int(value, 0, 10**12) for value in usage.values()), "invalid usage counts")
    total_in, cached = usage["input_tokens"], usage["cache_read_tokens"]
    need(total_in is None or cached is None or cached <= total_in, "cached input exceeds total input")


def index_turns(turns, seen):
    need(type(turns) is list and 1 <= len(turns) <= 256, "need a bounded root and descendant ledger")
    by_id = {}
    for turn in turns:
        fields(turn, TURN, "turn")
        turn_id = turn["id"]
        need(label(turn_id) and turn_id not in seen and turn_id not in by_id, "duplicate or invalid turn ID")
        need(label(turn["model"]) and (turn["effort"] is None or label(turn["effort"])) and turn["status"] in STATUSES,
             "invalid turn model, effort, or status")
        need(turn["parent"] is None or label(turn["parent"]), "invalid turn parent")
        validate_usage(turn["usage"])
        by_id[turn_id] = turn
    roots = [turn for turn in turns if turn["parent"] is None]
    need(len(roots) == 1, "expected one root turn")
    root = roots[0]
    for turn_id in by_id:
        cursor, visited = turn_id, set()
        while cursor != root["id"]:
            need(cursor in by_id and cursor not in visited, "unmatched or cyclic actor ancestry")
            visited.add(cursor)
            cursor = by_id[cursor]["parent"]
    seen.update(by_id)
    return root


def validate_rows(rows, plan):
    need(0 < len(rows) <= len(plan), "expected a nonempty prefix of the predeclared schedule")
    seen, control, source = set(), None, None
    for row, expected in zip(rows, plan):
        fields(row, ROW, "run")
        # Reject floats/bools masquerading as schedule indices.
        need(type(row["block"]) is int and type(row["position"]) is int, "invalid block or position type")
        need(all(row[key] == value for key, value in expected.items() if key != "request"),
             "run order, exact request, or frozen inputs do not match the plan")
        need(row["grader_after_sha256"] == expected["grader_sha256"], "grader drifted during the run")
        need(row["source"] in ("synthetic", "native"), "unknown study evidence source")
        source = source or row["source"]
        need(row["source"] == source, "cannot mix synthetic and native records")
        controls = row["controls"]
        fields(controls, CONTROLS, "controls")
        need(all(label(controls[key]) for key in ("host", "host_version", "active_model", "active_effort")),
             "host and active model controls must be identified")
        sig = controls["effective_settings_sha256"]
        need(controls["native_delegation"] is True and type(sig) is str and HEX.fullmatch(sig),
             "all arms require native delegation enabled and fingerprinted effective controls")
        control = control or controls
        need(controls == control, "effective controls changed within this study")
        need(row["worker_visibility"] in ("complete", "unknown")
             and row["accounting"] in ("exclusive", "unknown"), "invalid evidence classification")
        need(row["run_status"] in (*STATUSES, "not_started"), "invalid run status")
        if row["turns"] == []:
            need(row["run_status"] == "not_started" or
                 (row["run_status"] == "unknown" and row["worker_visibility"] == "unknown"),
                 "missing root turn without predispatch or unobservable outcome")
        else:
            root = index_turns(row["turns"], seen)
            need((root["model"], root["effort"]) == (controls["active_model"], controls["active_effort"]),
                 "observed root model or effort differs from the active model controls")
            need(root["status"] == row["run_status"], "root and run terminal status disagree")
        quality = row["quality"]
        fields(quality, ("check_passed", "critical_regression", "handoff_score"), "quality")
        need(nullable_bool(quality["check_passed"]) and nullable_bool(quality["critical_regression"])
             and (quality["handoff_score"] is None or bounded_int(quality["handoff_score"], 0, 3)),
             "invalid quality evidence")
        need(quality["check_passed"] is not True or row["run_status"] == "completed", "passing check without completed root")
        need(row["wall_seconds"] is None or finite(row["wall_seconds"]), "invalid wall time")
    return source


def pricing(data):
    fields(data, ("basis", "date", "source", "short_context_limit", "models"), "pricing snapshot")
    need(data["basis"] == PRICING and type(data["date"]) is str, "expected dated short-context pricing")
    need(date.fromisoformat(data["date"]).isoformat() == data["date"], "expected ISO pricing date")
    need(type(data["source"]) is str, "pricing source must be an HTTPS URL")
    url = urlparse(data["source"])
    need(url.scheme == "https" and url.hostname and not (url.username or url.password), "pricing source must be an HTTPS URL")
    need(bounded_int(data["short_context_limit"], 1, 10**12), "invalid short-context limit")
    need(type(data["models"]) is dict and bool(data["models"]), "pricing needs exact model IDs")
    for model, rates in data["models"].items():
        need(label(model), "invalid priced model ID")
        fields(rates, ("input", "cached_input", "output"), "model pricing")
        need(all(finite(rate, positive=True) for rate in rates.values()), "invalid model pricing")
    return data


def totals(row, prices):
    turns = row["turns"]
    if (row["worker_visibility"] != "complete" or row["accounting"] != "exclusive" or row["run_status"] == "unknown"
            or any(t["status"] == "unknown" or t["usage"] is None or None in t["usage"].values() for t in turns)):
        return None, None
    tokens = sum(t["usage"]["input_tokens"] + t["usage"]["output_tokens"] for t in turns)
    if prices is None:
        return tokens, None
    usd = Decimal(0)
    for turn in turns:
        usage = turn["usage"]
        model_rates = prices["models"].get(turn["model"])
        if model_rates is None or usage["cache_write_tokens"] != 0 or usage["input_tokens"] > prices["short_context_limit"]:
            return tokens, None
        cached = usage["cache_read_tokens"]
        units = {"input": usage["input_tokens"] - cached, "cached_input": cached, "output": usage["output_tokens"]}
        usd += sum(units[key] * Decimal(str(model_rates[key])) for key in units) / 1_000_000
    return tokens, usd


def average(values):
    return statistics.mean(values) if values and None not in values else None


def report(rows, plan, prices=None):
    source = validate_rows(rows, plan)
    if prices is not None:
        pricing(prices)
    result = {"source": source, "trust": "simulation" if source == "synthetic" else "operator_normalized_unverified",
              "planned": len(plan), "observed": len(rows),
              "complete_schedule": len(rows) == len(plan), "by_task": {},
              "pricing_basis": prices["basis"] if prices else None,
              "pricing_date": prices["date"] if prices else None,
              "pricing_sha256": paired.prompt_hash(json.dumps(prices, sort_keys=True)) if prices else None}
    for task in dict.fromkeys(entry["task"] for entry in plan):
        by_arm = result["by_task"][task] = {}
        for arm in ARMS:
            relevant = [row for row in rows if (row["task"], row["arm"]) == (task, arm)]
            dispatch = Counter("observed" if len(row["turns"]) > 1 else
                               "none" if row["worker_visibility"] == "complete" else "unknown" for row in relevant)
            measured = [totals(row, prices) for row in relevant]
            tokens, cost = [item[0] for item in measured], [item[1] for item in measured]
            passed = sum(row["quality"]["check_passed"] is True and row["quality"]["critical_regression"] is False
                         for row in relevant)
            observed = len(relevant)
            planned = sum(entry["task"] == task and entry["arm"] == arm for entry in plan)
            complete = observed == planned
            cost_mean = average(cost) if complete else None
            by_arm[arm] = {"observed": observed, "planned": planned, "passes": passed,
                           "checks_unknown": sum(row["quality"]["check_passed"] is None for row in relevant),
                           "critical_regressions": sum(row["quality"]["critical_regression"] is True for row in relevant),
                           "regressions_unknown": sum(row["quality"]["critical_regression"] is None for row in relevant),
                           "handoff_score_mean": average([row["quality"]["handoff_score"] for row in relevant]) if complete else None,
                           "dispatch": {name: dispatch[name] for name in ("observed", "none", "unknown")},
                           "run_statuses": dict(Counter(row["run_status"] for row in relevant)),
                           "worker_efforts": dict(Counter(turn["effort"] or "unknown" for row in relevant
                                                          for turn in row["turns"] if turn["parent"] is not None)),
                           "usage_covered": sum(value is not None for value in tokens),
                           "priced": sum(value is not None for value in cost),
                           "mean_tokens": average(tokens) if complete else None,
                           "mean_wall_seconds": average([row["wall_seconds"] for row in relevant]) if complete else None,
                           "mean_estimated_usd": float(cost_mean) if cost_mean is not None else None,
                           "estimated_usd_per_pass": float(sum(cost) / passed) if cost_mean is not None and passed else None}
    return result


def synthetic(plan):
    """Exercise a delegating stock arm, nested turns and retained accounting failures."""
    for i, item in enumerate(plan):
        arm = item["arm"]
        turns = [{"id": f"example-{i}-root", "parent": None, "model": "example/active", "status": "completed",
                  "effort": "low", "usage": dict(zip(paired.USAGE_KEYS, (120, 40, 30, 0)))}]
        if arm != "stock_natural" or item["task"] != "T04":
            turns.append({"id": f"example-{i}-child", "parent": turns[-1]["id"], "model": "example/worker",
                          "effort": "low", "status": "completed", "usage": dict(zip(paired.USAGE_KEYS, (60, 20, 0, 0)))})
        if arm == "stock_explicit" and item["task"] == "T09":
            turns.append({"id": f"example-{i}-grandchild", "parent": turns[-1]["id"], "model": "example/worker",
                          "effort": None, "status": "failed", "usage": None})
        yield {**{key: value for key, value in item.items() if key != "request"}, "source": "synthetic",
               "grader_after_sha256": item["grader_sha256"],
               "controls": {"host": "example", "host_version": "0", "active_model": "example/active", "active_effort": "low",
                            "effective_settings_sha256": paired.prompt_hash("synthetic-controls"), "native_delegation": True},
               "worker_visibility": "complete", "accounting": "exclusive", "run_status": "completed", "turns": turns,
               "quality": {"check_passed": not (arm == "stock_explicit" and item["task"] == "T09"),
                           "critical_regression": False, "handoff_score": 2}, "wall_seconds": 2}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=TASKS, action="append", help="include a task; default is all three")
    parser.add_argument("--blocks", type=int, default=1, help="predeclared number of three-arm blocks per task")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan", help="print the offline schedule with exact requests and fingerprints")
    inspect = commands.add_parser("report", help="validate and summarize an ordered JSONL ledger")
    inputs = inspect.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--synthetic", action="store_true")
    inputs.add_argument("--records", type=Path)
    inspect.add_argument("--rates", type=Path)
    try:
        args = parser.parse_args(argv)
        tasks = args.task or TASKS
        need(len(set(tasks)) == len(tasks), "each selected task may appear only once")
        plan = build_plan(tasks, args.blocks)
        if args.command == "plan":
            print(json.dumps({"live_runs": 0, "native_delegation_required_in_all_arms": True, "schedule": plan}, indent=2))
            return 0
        rows = list(synthetic(plan)) if args.synthetic else [decode(line) for line in read_file(args.records).splitlines() if line.strip()]
        prices = decode(read_file(args.rates)) if args.rates else None
        summary = report(rows, plan, prices)
        print(json.dumps(summary, indent=2, allow_nan=False))
        return 0 if summary["complete_schedule"] else 3
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        print(f"native-default study: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
