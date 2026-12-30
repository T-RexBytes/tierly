"""Reconcile ordered Windows run folders into paired records without model calls."""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sys

import windows_run as windows

paired = windows.paired
BASIS = "standard-short-api-equivalent"


def read_object(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path.name}")
    return data


def validate_prices(prices):
    if prices.get("basis") != BASIS or not isinstance(prices.get("source"), str) or not prices["source"].startswith("https://"):
        raise ValueError("price snapshot must identify the standard short-context API basis and HTTPS source")
    if not isinstance(prices.get("date"), str) or date.fromisoformat(prices["date"]).isoformat() != prices["date"]:
        raise ValueError("price snapshot needs a YYYY-MM-DD observation date")
    limit = prices.get("short_context_limit")
    if type(limit) is not int or limit <= 0 or not isinstance(prices.get("models"), dict):
        raise ValueError("price snapshot needs a short-context limit and model rates")
    for model, rates in prices["models"].items():
        if not isinstance(rates, dict) or set(rates) != {"input", "cached_input", "output"}:
            raise ValueError(f"missing input, cached input, or output rate for {model}")
        for rate in rates.values():
            if not paired._is_nonnegative_number(rate) or rate <= 0:
                raise ValueError(f"expected positive finite rates for {model}")


def price(usage, model, prices) -> Decimal | None:
    rates = prices["models"].get(model)
    if rates is None or usage is None or None in usage.values():
        return None
    total_in, out, cached, write = (usage[key] for key in paired.USAGE_KEYS)
    # Unknown cache-write retention is not interchangeable with ordinary input pricing.
    # A sum below the cap also proves no individual request in the turn exceeded it.
    if cached > total_in or write != 0 or total_in > prices["short_context_limit"]:
        return None
    rates = {key: Decimal(str(value)) for key, value in rates.items()}
    return ((total_in - cached) * rates["input"] + cached * rates["cached_input"] + out * rates["output"]) / 1_000_000


def prove_turn(turn, expected_usage, model, effort, seen):
    if turn.get("dispatched") is not True:
        if expected_usage is not None:
            raise ValueError("usage without confirmed dispatch")
        return False
    if turn.get("model") != model or turn.get("effort") != effort or windows.usage(turn) != expected_usage:
        raise ValueError("host turn does not match model, effort, or usage in record")
    identity = turn.get("thread_id"), turn.get("turn_id")
    if not all(isinstance(value, str) and value for value in identity) or identity in seen:
        raise ValueError("missing or duplicate host turn identity")
    seen.add(identity)
    # A last observed snapshot during an interrupted turn is not known to be the final charge.
    return turn.get("terminal_status") == "completed"


def verify_receipts(root, record, evidence):
    task = record["task"]
    work = root / "scratch/workspace"
    trusted = root / "trusted"
    if (paired.grader_digest(trusted / f"check_{task.lower()}.py", task) != record["grader_after_sha256"]
            or paired.tree_digest(trusted / "fixture") != record["fixture_sha256"]):
        raise ValueError("inspected grader or trusted fixture changed after the run")
    actions = evidence.get("actions", [])
    delegated = windows.is_delegated(task, record["variant"])
    expected_actor = "worker" if delegated else "master"
    completed_names = []
    grade_seen = False
    for event in actions:
        if event.get("actor") != expected_actor or grade_seen:
            raise ValueError("invalid action actor or action after grading")
        if event["action"] == "grade":
            grade_seen = True
            if "workspace_sha256" in event and (paired.tree_digest(work) != event["workspace_sha256"]
                    or event.get("grader_sha256") != record["grader_after_sha256"]):
                raise ValueError("checked workspace or grader no longer matches the receipt")
        elif event["action"] == "edit":
            path = event.get("path")
            if path not in windows.SCOPES[task].owned or path in completed_names:
                raise ValueError("edit receipt has an unauthorized or repeated path")
            completed_names.append(path)
            if "sha256" in event:
                owned = windows.native.approved_file(work, path)
                if event["sha256"] != windows.digest(windows.native.read_bounded(owned)):
                    raise ValueError("owned bytes no longer match the edit receipt")
        elif "termination" not in event:
            raise ValueError("unrecognized native action")
    if record["check_passed"]:
        grader = evidence.get("grader_output", {})
        if (grader.get("exitCode") != 0 or grader.get("stdout", "").strip() != "PASS"):
            raise ValueError("passing check does not match observed grader output")
        if (not grade_seen or set(completed_names) != set(windows.SCOPES[task].owned)
                or any(event.get("exit_code") != 0 or "sha256" not in event for event in actions[:-1])
                or actions[-1].get("exit_code") != 0 or "workspace_sha256" not in actions[-1]):
            raise ValueError("passing check has missing or unsuccessful action receipts")


def reconcile(roots, prices, entries):
    validate_prices(prices)
    rows = [read_object(root / "record.json") for root in roots]
    errors = paired.validate_records(rows, entries)
    if errors:
        raise ValueError("\n".join(errors))
    rate_digest = paired.prompt_hash(json.dumps(prices, sort_keys=True))
    seen = set()
    last_start = 0
    for root, row in zip(roots, rows):
        host = read_object(root / "host.json")
        started = host.get("started_ns")
        if type(started) is not int or started <= last_start:
            raise ValueError("supply unique Windows run folders in observed execution order")
        last_start = started
        if row["total_estimated_cost_usd"] is not None:
            raise ValueError("expected a raw, unpriced record")
        if host.get("record_sha256") != paired.prompt_hash(json.dumps(row, sort_keys=True)):
            raise ValueError("run record no longer matches the host evidence")
        if (row["failure"] != host.get("failure") or row["check_passed"] != host.get("check_passed", False)
                or row["actual_dispatch"]["worker_ran"] is not host.get("worker", {}).get("dispatched", False)):
            raise ValueError("run outcome differs from host evidence")
        verify_receipts(root, row, host)
        parent_cost = None
        worker_cost = None
        dispatch = row["actual_dispatch"]
        if prove_turn(host.get("master", {}), row["parent_usage"], row["active_model"], row["effort"], seen):
            parent_cost = price(row["parent_usage"], row["active_model"], prices)
        if dispatch["worker_ran"] is False:
            worker_cost = Decimal(0)
        elif prove_turn(host.get("worker", {}), row["worker_usage"], dispatch["worker_model"], dispatch["effort"], seen):
            worker_cost = price(row["worker_usage"], dispatch["worker_model"], prices)
        if parent_cost is not None and worker_cost is not None:
            total = float(parent_cost + worker_cost)
            if paired._is_nonnegative_number(total):
                row["total_estimated_cost_usd"] = total
        row["pricing"] = {"basis": BASIS, "date": prices["date"], "source": prices["source"], "sha256": rate_digest}
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rates", type=Path, required=True)
    parser.add_argument("case", type=Path, nargs="+", help="disposable run folders in actual execution order")
    args = parser.parse_args(argv)
    try:
        _, entries = paired.load_task_set()
        for row in reconcile(args.case, read_object(args.rates), entries):
            print(json.dumps(row, ensure_ascii=True))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"reconciliation failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
