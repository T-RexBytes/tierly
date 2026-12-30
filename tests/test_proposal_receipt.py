import json
from pathlib import Path
import subprocess
import sys

import pytest

from integrations.proof import cli, receipt


@pytest.mark.parametrize(("case", "status", "expected"), [
    ("accepted", 0, "replay_completed"),
    ("rejected", 3, "replay_rejected"),
    ("unavailable", 3, "blocked"),
])
def test_demo_replays_deterministically(case, status, expected, capsys):
    args = ["demo", "--case", case, "--json"]
    assert cli.main(args) == status
    first = capsys.readouterr().out
    assert cli.main(args) == status
    assert capsys.readouterr().out == first
    assert receipt.decode(first.encode())["outcome"] == expected
    assert '"dispatch":"not_live"' in first
    assert all(text not in first for text in ("alpha", "beta", "demo/worker", cli.TASK))


def test_contradictory_fixture_stops_without_receipt(capsys):
    assert cli.main(["demo", "--case", "contradictory", "--json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "contradictory" in captured.err


@pytest.mark.parametrize("change", [
    {"extra": "VERY_PRIVATE_SOURCE"},
    {"source": "native"},
    {"dispatch": "confirmed"},
    {"isolation": "host_confirmed"},
    {"proposal": "received"},
    {"review": "not_performed"},
    {"terminal": "not_started"},
    {"selection": "unavailable"},
    {"outcome": "proposal_ready"},
    {"schema": "tierly.proposal-receipt/v2"},
])
def test_verify_rejects_promoted_or_leaky_replay(tmp_path, capsys, change):
    raw = {**cli.replay("accepted"), **change}
    path = tmp_path / "PRIVATE_PROJECT_PATH.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert cli.main(["verify", str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and err
    assert "VERY_PRIVATE_SOURCE" not in err and "PRIVATE_PROJECT_PATH" not in err


@pytest.mark.parametrize("raw", [b'\xff', b'{"source":"native","source":"replay"}', b'[]',
                               b'{' * (receipt.MAX_RECEIPT_BYTES + 1)])
def test_verify_rejects_malformed_duplicate_or_oversized_input(raw):
    with pytest.raises(ValueError):
        receipt.decode(raw)


def test_native_outcome_needs_both_dispatch_and_completion():
    values = dict(source="native", selection="distinct", isolation="host_confirmed")
    assert receipt.build(**values, dispatch="unknown", terminal="completed")["outcome"] == "unverified"
    assert receipt.build(**values, dispatch="unknown", terminal="cancelled")["outcome"] == "cancelled"
    with pytest.raises(ValueError, match="confirmed completion"):
        receipt.build(**values, dispatch="unknown", terminal="completed", proposal="received")
    with pytest.raises(ValueError, match="confirmed completion"):
        receipt.build(**values, dispatch="confirmed", terminal="failed", proposal="received")


def test_schema_tracks_runtime_allowlists():
    schema = json.loads((Path(receipt.__file__).parent / "receipt-v1.schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) == {"schema", *receipt.FIELDS, "outcome"}
    assert schema["additionalProperties"] is False
    assert schema["properties"]["schema"]["const"] == receipt.SCHEMA
    for field, enums in {**receipt.FIELDS, "outcome": receipt.OUTCOMES}.items():
        assert schema["properties"][field]["enum"] == list(enums)


def test_cli_works_outside_the_checkout_and_verifies_stdin(tmp_path):
    command = [sys.executable, str(Path(cli.__file__).resolve())]
    record = subprocess.run([*command, "demo", "--json"], cwd=tmp_path, check=True, capture_output=True, timeout=10)
    valid = subprocess.run([*command, "verify", "-"], cwd=tmp_path, input=record.stdout,
                           check=True, capture_output=True, timeout=10)
    assert b"not authenticated" in valid.stdout
    assert not list(tmp_path.iterdir())


def test_profiler_reports_separate_offline_measurements(tmp_path):
    script = Path(cli.__file__).with_name("perf.py").resolve()
    result = subprocess.run([sys.executable, str(script), "--runs", "2"], cwd=tmp_path,
                            capture_output=True, check=True, timeout=20)
    stats = json.loads(result.stdout)
    assert stats["scope"] == "local_only_no_host_no_model" and stats["samples_per_operation"] == 2
    for operation in ("python_process", "fresh_process_verify", "fresh_process_demo", "in_process_verify"):
        assert 0 <= stats[operation]["median_ms"] <= stats[operation]["p95_ms"]
    assert not list(tmp_path.iterdir())
