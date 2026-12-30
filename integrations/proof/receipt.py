"""Content-free proposal receipts. Validation checks consistency, not authenticity."""

from __future__ import annotations

import json

SCHEMA = "tierly.proposal-receipt/v1"
MAX_RECEIPT_BYTES = 4096
FIELDS = {
    "source": ("replay", "native"),
    "selection": ("inactive", "unavailable", "distinct"),
    "dispatch": ("not_live", "not_dispatched", "confirmed", "unknown"),
    "isolation": ("not_confirmed", "fixture_only", "host_confirmed"),
    "terminal": ("not_started", "completed", "failed", "cancelled", "unknown"),
    "proposal": ("not_received", "replayed", "received"),
    "review": ("not_performed", "fixture_accepted", "fixture_rejected"),
}
OUTCOMES = ("inactive", "blocked", "replay_completed", "replay_rejected", "proposal_ready",
            "failed", "cancelled", "unverified")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def outcome(evidence: dict) -> str:
    """Derive the outcome rather than trusting a producer-supplied verdict."""
    for field, values in FIELDS.items():
        require(evidence[field] in values, f"invalid receipt {field}")
    source, selected, dispatch, isolation, terminal, proposal, review = (
        evidence[field] for field in FIELDS
    )
    if source == "replay":
        require(dispatch == "not_live" and isolation != "host_confirmed" and proposal != "received",
                "replay cannot claim live evidence")
    else:
        require(dispatch != "not_live" and isolation != "fixture_only" and proposal != "replayed"
                and review == "not_performed", "native receipts cannot claim fixture evidence or review")

    no_dispatch = "not_live" if source == "replay" else "not_dispatched"
    if selected != "distinct" or terminal == "not_started":
        require(dispatch == no_dispatch and terminal == "not_started" and proposal == "not_received"
                and review == "not_performed" and (selected == "distinct" or isolation == "not_confirmed"),
                "an unstarted proposal cannot carry execution evidence")
        return "inactive" if selected == "inactive" else "blocked"

    if source == "replay":
        require(terminal == "completed" and isolation == "fixture_only" and proposal == "replayed"
                and review in ("fixture_accepted", "fixture_rejected"),
                "replay requires a completed fixture with an explicit review verdict")
        return "replay_completed" if review == "fixture_accepted" else "replay_rejected"

    require(dispatch in ("confirmed", "unknown") and isolation == "host_confirmed",
            "native turn evidence requires an isolated worker and an attempted turn")
    if proposal == "received":
        require(dispatch == "confirmed" and terminal == "completed", "proposal needs confirmed completion")
        return "proposal_ready"
    if terminal in ("failed", "cancelled"):
        return terminal
    return "unverified"


def build(*, source: str, selection: str, dispatch: str, isolation: str = "not_confirmed",
          terminal: str = "not_started", proposal: str = "not_received", review: str = "not_performed") -> dict:
    """Build from typed signals only; never copy an input object or raw log into a receipt."""
    evidence = {"source": source, "selection": selection, "dispatch": dispatch, "isolation": isolation,
                "terminal": terminal, "proposal": proposal, "review": review}
    return {"schema": SCHEMA, **evidence, "outcome": outcome(evidence)}


def validate(receipt: dict) -> dict:
    require(type(receipt) is dict and receipt.keys() == {"schema", *FIELDS, "outcome"}, "invalid receipt fields")
    require(receipt["schema"] == SCHEMA, "unsupported receipt schema")
    require(receipt["outcome"] == outcome(receipt), "receipt outcome contradicts evidence")
    return receipt


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate JSON field")
        obj[key] = value
    return obj


def decode(data: bytes) -> dict:
    require(len(data) <= MAX_RECEIPT_BYTES, "receipt exceeds size limit")
    try:
        return validate(json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("invalid receipt JSON") from exc


def encode(receipt: dict) -> str:
    return json.dumps(validate(receipt), sort_keys=True, separators=(",", ":"))
