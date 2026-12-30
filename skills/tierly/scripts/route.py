#!/usr/bin/env python3
"""Config and route selection helper for the Tierly skill.

Standard-library-only and harness-agnostic. This helper reads and validates
``~/.tierly/config.json`` and selects a manual, pinned, or automatic worker
route for one invocation. It is configuration and selection logic only; it
does not call, dispatch, or wrap any worker model.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path

CONFIG_RELATIVE = Path(".tierly") / "config.json"
SCHEMA_VERSION = 1
ALLOWED_EFFORTS = ("low", "medium")

_TOP_LEVEL_KEYS = {"schema_version", "orchestrator", "worker"}
_WORKER_KEYS = {"mode", "model"}


def default_config() -> dict:
    """Return a fresh default config dict."""
    return {
        "schema_version": SCHEMA_VERSION,
        "orchestrator": "active",
        "worker": {"mode": "auto", "model": None},
    }


def config_path(home: Path | None = None) -> Path:
    """Return the config path relative to the user's home directory."""
    base = Path.home() if home is None else Path(home)
    return base / CONFIG_RELATIVE


def _invalid(error: str) -> dict:
    return {"status": "invalid", "config": None, "error": error}


def load_config(path: Path) -> dict:
    """Load and validate a Tierly config file without writing anything."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return {"status": "absent", "config": None, "error": None}
    except UnicodeDecodeError as exc:
        return _invalid(f"cannot decode config as UTF-8: {exc}")
    except OSError as exc:
        return _invalid(f"cannot read config: {exc}")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return _invalid(f"invalid JSON: {exc}")
    if not isinstance(data, dict):
        return _invalid("config must be a JSON object")
    if set(data.keys()) != _TOP_LEVEL_KEYS:
        return _invalid(
            "config must have exact top-level keys: schema_version, orchestrator, worker"
        )

    version = data.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
        return _invalid("schema_version must be the integer 1")

    orchestrator = data.get("orchestrator")
    if not isinstance(orchestrator, str) or not orchestrator.strip():
        return _invalid("orchestrator must be a non-empty string")

    worker = data.get("worker")
    if not isinstance(worker, dict) or set(worker.keys()) != _WORKER_KEYS:
        return _invalid("worker must be an object with exact keys: mode, model")

    mode = worker.get("mode")
    if mode not in ("auto", "pinned"):
        return _invalid("worker.mode must be 'auto' or 'pinned'")

    model = worker.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        return _invalid("worker.model must be null or a non-empty string")

    return {
        "status": "valid",
        "config": {
            "schema_version": SCHEMA_VERSION,
            "orchestrator": orchestrator,
            "worker": {"mode": mode, "model": model},
        },
        "error": None,
    }


def _result(
    *,
    route: str,
    worker_selected: bool,
    worker_model: str | None,
    effort: str | None,
    fallback_reason: str | None,
    config_path_str: str,
    config_status: str,
) -> dict:
    return {
        "route": route,
        "worker_selected": worker_selected,
        "worker_ran": False,
        "worker_model": worker_model,
        "effort": effort,
        "fallback_reason": fallback_reason,
        "config_path": config_path_str,
        "config_status": config_status,
    }


def _fallback(reason: str, config_path_str: str, config_status: str) -> dict:
    return _result(
        route="fallback",
        worker_selected=False,
        worker_model=None,
        effort=None,
        fallback_reason=reason,
        config_path_str=config_path_str,
        config_status=config_status,
    )


def _find_entry(catalog: list[dict], model_id: str) -> dict | None:
    if not isinstance(catalog, list):
        return None
    for entry in catalog:
        if isinstance(entry, dict) and entry.get("id") == model_id:
            return entry
    return None


def _is_usable(entry: dict, *, catalog_filtered: bool = False) -> bool:
    return all(entry.get(flag, catalog_filtered) is True for flag in ("available", "permitted"))


def _supports_effort(entry: dict, effort: str) -> bool:
    efforts = entry.get("efforts")
    return isinstance(efforts, list) and effort in efforts


def _rate(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def _price(entry: dict) -> tuple[float, float] | None:
    input_rate = _rate(entry.get("input_usd_per_million"))
    output_rate = _rate(entry.get("output_usd_per_million"))
    if input_rate is None or output_rate is None:
        return None
    return input_rate, output_rate


def _expected_cost(
    rates: tuple[float, float], input_tokens: int, output_tokens: int
) -> float:
    input_rate, output_rate = rates
    return input_tokens / 1_000_000 * input_rate + output_tokens / 1_000_000 * output_rate


def _atomic_write(path: Path, config: dict) -> None:
    payload = json.dumps(config, indent=2) + "\n"
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def _validate_catalog_worker(
    catalog: list[dict] | None,
    model_id: str,
    effort: str,
    *,
    catalog_filtered: bool = False,
) -> str | None:
    """Return a fallback reason for a selected model when a catalog is provided."""
    if catalog is None:
        return None
    entry = _find_entry(catalog, model_id)
    if entry is None or not _is_usable(entry, catalog_filtered=catalog_filtered):
        return "worker_unavailable"
    if not _supports_effort(entry, effort):
        return "unsupported_effort"
    return None


def resolve_route(
    active_model: str,
    *,
    config_file: Path | None = None,
    home: Path | None = None,
    worker_model: str | None = None,
    effort: str = "low",
    catalog: list[dict] | None = None,
    catalog_filtered: bool = False,
    expected_input_tokens: int | None = None,
    expected_output_tokens: int | None = None,
) -> dict:
    """Choose the worker route for one invocation and save auto selections.

    The result has the keys ``route``, ``worker_selected``, ``worker_ran``,
    ``worker_model``, ``effort``, ``fallback_reason``, ``config_path``, and
    ``config_status``. This helper only selects a route: ``worker_ran`` is
    always ``False``. ``catalog_filtered=True`` means the host explicitly
    guarantees the supplied catalog already contains only available and
    permitted models; otherwise entries must carry explicit true ``available``
    and ``permitted`` booleans. Explicit values other than ``True`` always block.
    """
    path = Path(config_file) if config_file is not None else config_path(home)
    path_str = str(path)

    loaded = load_config(path)
    if loaded["status"] == "valid":
        config_status = "unchanged"
    elif loaded["status"] == "absent":
        config_status = "absent"
    else:
        config_status = "invalid"

    config = loaded["config"]

    # 1. An explicit orchestrator pin never switches the active chat and never writes.
    if loaded["status"] == "valid":
        orchestrator = config["orchestrator"]
        if orchestrator != "active" and orchestrator != active_model:
            return _fallback("orchestrator_pin_mismatch", path_str, config_status)

    # 2. A one-run worker model selects the manual path and never writes config.
    if worker_model is not None:
        requested = worker_model.strip() if isinstance(worker_model, str) else ""
        if not requested:
            return _fallback("missing_worker_model", path_str, config_status)
        if (
            loaded["status"] == "valid"
            and config["worker"]["mode"] == "pinned"
            and config["worker"]["model"] is not None
            and requested != config["worker"]["model"]
        ):
            return _fallback("worker_pin_conflict", path_str, config_status)
        if requested == active_model:
            return _fallback("same_model_worker", path_str, config_status)
        if effort not in ALLOWED_EFFORTS:
            return _fallback("unsupported_effort", path_str, config_status)
        reason = _validate_catalog_worker(
            catalog, requested, effort, catalog_filtered=catalog_filtered
        )
        if reason is not None:
            return _fallback(reason, path_str, config_status)
        return _result(
            route="manual",
            worker_selected=True,
            worker_model=requested,
            effort=effort,
            fallback_reason=None,
            config_path_str=path_str,
            config_status=config_status,
        )

    # 3. No one-run worker model: consult the config file.
    if loaded["status"] == "invalid":
        return _fallback("invalid_config", path_str, config_status)

    if loaded["status"] == "absent":
        config = default_config()

    worker = config["worker"]

    if worker["mode"] == "pinned":
        pinned_model = worker["model"]
        if pinned_model is None:
            return _fallback("missing_worker_model", path_str, config_status)
        if pinned_model == active_model:
            return _fallback("same_model_worker", path_str, config_status)
        if effort not in ALLOWED_EFFORTS:
            return _fallback("unsupported_effort", path_str, config_status)
        reason = _validate_catalog_worker(
            catalog, pinned_model, effort, catalog_filtered=catalog_filtered
        )
        if reason is not None:
            return _fallback(reason, path_str, config_status)
        return _result(
            route="pinned",
            worker_selected=True,
            worker_model=pinned_model,
            effort=effort,
            fallback_reason=None,
            config_path_str=path_str,
            config_status=config_status,
        )

    # Auto mode.
    if effort not in ALLOWED_EFFORTS:
        return _fallback("unsupported_effort", path_str, config_status)

    if not isinstance(catalog, list) or not catalog:
        return _fallback("model_discovery_unavailable", path_str, config_status)

    if (
        isinstance(expected_input_tokens, bool)
        or not isinstance(expected_input_tokens, int)
        or expected_input_tokens < 0
        or isinstance(expected_output_tokens, bool)
        or not isinstance(expected_output_tokens, int)
        or expected_output_tokens < 0
    ):
        return _fallback("workload_unknown", path_str, config_status)

    active_entry = None
    for entry in catalog:
        if (
            isinstance(entry, dict)
            and entry.get("id") == active_model
            and isinstance(entry.get("provider"), str)
            and entry["provider"].strip()
        ):
            active_entry = entry
            break
    if active_entry is None:
        return _fallback("active_model_unavailable", path_str, config_status)

    active_provider = active_entry["provider"]
    active_price = _price(active_entry)
    if active_price is None:
        return _fallback("pricing_unavailable", path_str, config_status)

    same_provider: list[dict] = []
    for entry in catalog:
        if not isinstance(entry, dict):
            continue
        if entry.get("provider") != active_provider:
            continue
        entry_id = entry.get("id")
        if not isinstance(entry_id, str) or not entry_id.strip() or entry_id == active_model:
            continue
        same_provider.append(entry)

    usable = [
        entry
        for entry in same_provider
        if _is_usable(entry, catalog_filtered=catalog_filtered)
    ]
    if not usable:
        if same_provider:
            return _fallback("worker_unavailable", path_str, config_status)
        return _fallback("same_model_worker", path_str, config_status)

    effort_candidates = [entry for entry in usable if _supports_effort(entry, effort)]
    if not effort_candidates:
        return _fallback("unsupported_effort", path_str, config_status)

    priced: list[tuple[dict, tuple[float, float]]] = []
    for entry in effort_candidates:
        price = _price(entry)
        if price is not None:
            priced.append((entry, price))
    if not priced:
        return _fallback("pricing_unavailable", path_str, config_status)

    active_cost = _expected_cost(
        active_price, expected_input_tokens, expected_output_tokens
    )

    def _best_cost(price: tuple[float, float]) -> float:
        return _expected_cost(price, expected_input_tokens, expected_output_tokens)

    best_entry, best_price = min(
        priced,
        key=lambda item: (_best_cost(item[1]), item[0]["id"]),
    )
    best_cost = _best_cost(best_price)
    if best_cost >= active_cost:
        return _fallback("no_cheaper_worker", path_str, config_status)

    selected = best_entry["id"]
    existing_model = config["worker"]["model"] if loaded["status"] == "valid" else None
    need_write = loaded["status"] != "valid" or existing_model != selected
    if need_write:
        if loaded["status"] == "valid":
            new_config = {
                "schema_version": SCHEMA_VERSION,
                "orchestrator": config["orchestrator"],
                "worker": {"mode": "auto", "model": selected},
            }
        else:
            new_config = default_config()
            new_config["worker"]["model"] = selected
        try:
            _atomic_write(path, new_config)
        except OSError:
            return _fallback("config_write_blocked", path_str, "blocked")
        config_status = "saved"

    return _result(
        route="auto",
        worker_selected=True,
        worker_model=selected,
        effort=effort,
        fallback_reason=None,
        config_path_str=path_str,
        config_status=config_status,
    )


def format_report(
    decision: dict,
    *,
    status: str,
    worker_ran: bool,
    worker_model: str | None = None,
    effort: str | None = None,
    usage: dict | None = None,
) -> dict:
    """Report host evidence. A denial, failure, or cancellation can precede dispatch."""
    if type(worker_ran) is not bool:
        raise ValueError("worker_ran must be confirmed by the host")
    if status not in ("ok", "failed", "cancelled", "denied", "not_dispatched"):
        raise ValueError("invalid worker status")
    if (status == "ok" and not worker_ran) or (status == "not_dispatched" and worker_ran):
        raise ValueError("worker status contradicts worker_ran")
    if not worker_ran and any(value is not None for value in (worker_model, effort, usage)):
        raise ValueError("actual worker details require dispatch")
    return {
        "route": decision.get("route"),
        "worker_selected": decision.get("worker_selected"),
        "worker_ran": worker_ran,
        "worker_model": worker_model,
        "effort": effort,
        "status": status,
        "fallback_reason": decision.get("fallback_reason"),
        "usage": usage if usage is not None else "unknown",
        "retry": False,
    }
