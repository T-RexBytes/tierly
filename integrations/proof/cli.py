#!/usr/bin/env python3
"""Replay a frozen proposal locally, or validate a content-free Tierly receipt."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from integrations.proof import receipt  # noqa: E402

TASK = "Propose one regression test for a CSV parser that drops empty fields."
EXAMPLE = {"line": "alpha,,beta", "expected": ["alpha", "", "beta"]}


def replay(case: str) -> dict:
    # Receipt verification does not load the routing helper at all.
    sys.path.insert(0, str(ROOT / "skills/tierly/scripts"))
    try:
        import route
    finally:
        sys.path.pop(0)
    # Never read the real user's routing config. Use the real router with frozen inputs.
    with tempfile.TemporaryDirectory(prefix="tierly-demo-") as scratch:
        selection = route.resolve_route(
            "demo/active", worker_model="demo/worker", config_file=Path(scratch) / "absent.json",
            catalog=[{"id": "demo/worker", "available": case != "unavailable",
                      "permitted": True, "efforts": ["low"]}],
        )
    replayed = {"completed": case != "unavailable", "tool_calls": int(case == "contradictory")}
    if not selection["worker_selected"]:
        receipt.require(not replayed["completed"], "replay completion contradicts unavailable worker")
        return receipt.build(source="replay", selection="unavailable", dispatch="not_live")
    receipt.require(replayed["completed"] and replayed["tool_calls"] == 0,
                    "replayed proposal has contradictory tool or completion evidence")
    proposal = EXAMPLE if case != "rejected" else {**EXAMPLE, "expected": ["alpha", "beta"]}
    # Review the fixture's assertion as data; neither the model nor its proposed code runs.
    fields = proposal["line"].split(",")
    current = [part for part in fields if part]
    accepts = proposal["expected"] == fields and current != fields
    return receipt.build(source="replay", selection="distinct", dispatch="not_live", isolation="fixture_only",
                         terminal="completed", proposal="replayed",
                         review="fixture_accepted" if accepts else "fixture_rejected")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="run the synthetic parser proposal without a model")
    demo.add_argument("--case", choices=("accepted", "rejected", "unavailable", "contradictory"), default="accepted")
    demo.add_argument("--json", action="store_true", help="emit only the content-free receipt")
    verify = sub.add_parser("verify", help="check receipt shape and consistency, not authenticity")
    verify.add_argument("receipt", help="JSON file or '-' for standard input")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            size = receipt.MAX_RECEIPT_BYTES + 1
            if args.receipt == "-":
                data = sys.stdin.buffer.read(size)
            else:
                with Path(args.receipt).open("rb") as stream:
                    data = stream.read(size)
            record = receipt.decode(data)
            print(f"Receipt is consistent: {record['source']}/{record['outcome']} (not authenticated)")
            return 0
        record = replay(args.case)
        if args.json:
            print(receipt.encode(record))
        else:
            print(f"Tierly proposal demo [OFFLINE REPLAY]\nTask: {TASK}")
            if record["proposal"] == "replayed":
                print("Fixture proposal: assert fields('alpha,,beta') == ['alpha', '', 'beta']"
                      if args.case != "rejected" else "Fixture proposal: accept the current, incorrect two-field output")
            print(f"Selection: {record['selection']} | Review: {record['review']} | Live dispatch: none")
            print(f"Outcome: {record['outcome']}")
        return 0 if record["outcome"] == "replay_completed" else 3
    except (OSError, ValueError) as exc:
        # Never echo the filename, raw JSON, or unvalidated values on failure.
        print(f"Tierly: {exc if type(exc) is ValueError else 'receipt could not be read'}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
