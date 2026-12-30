#!/usr/bin/env python3
"""Measure local startup and receipt work, not native host or model latency."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from integrations.proof import receipt  # noqa: E402


def measure(count, operation):
    samples = []
    for _ in range(count):
        start = time.perf_counter_ns()
        operation()
        samples.append((time.perf_counter_ns() - start) / 1_000_000)
    samples.sort()
    return {"median_ms": round(statistics.median(samples), 3),
            "p95_ms": round(samples[math.ceil(.95 * count) - 1], 3)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=25)
    args = parser.parse_args(argv)
    if not 1 <= args.runs <= 100:
        parser.error("--runs must be between 1 and 100")
    cli = str(Path(__file__).with_name("cli.py").resolve())
    data = receipt.encode(receipt.build(source="replay", selection="distinct", dispatch="not_live",
                                       isolation="fixture_only", terminal="completed", proposal="replayed",
                                       review="fixture_accepted")).encode("utf-8")

    def launch(*command, payload=b""):
        subprocess.run([sys.executable, *command], input=payload, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=10)

    print(json.dumps({
        "scope": "local_only_no_host_no_model", "platform": platform.system(),
        "python": platform.python_version(), "samples_per_operation": args.runs,
        "python_process": measure(args.runs, lambda: launch("-c", "pass")),
        "fresh_process_verify": measure(args.runs, lambda: launch(cli, "verify", "-", payload=data)),
        "fresh_process_demo": measure(args.runs, lambda: launch(cli, "demo", "--json")),
        "in_process_verify": measure(args.runs, lambda: receipt.decode(data)),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
