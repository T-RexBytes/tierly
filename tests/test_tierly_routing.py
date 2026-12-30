"""Offline tests for S3 Tierly config validation and route selection."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skills" / "tierly" / "scripts"))

import route  # noqa: E402

ACTIVE = "active/model-a"
PROVIDER = "prov-a"
SMALL = "prov-a/small"
WORKLOAD = {"expected_input_tokens": 1_000_000, "expected_output_tokens": 500_000}
_MISSING = object()


def model(
    model_id: str,
    *,
    provider: str = PROVIDER,
    input_rate: object = 0.5,
    output_rate: object = 1.0,
    efforts: tuple[str, ...] = ("low", "medium"),
    available: object = True,
    permitted: object = True,
    eligible: object = True,
) -> dict:
    data = {
        "id": model_id,
        "provider": provider,
        "efforts": list(efforts),
    }
    if available is not _MISSING:
        data["available"] = available
    if permitted is not _MISSING:
        data["permitted"] = permitted
    if eligible is not _MISSING:
        data["task_eligible"] = eligible
    if input_rate is not _MISSING:
        data["input_usd_per_million"] = input_rate
    if output_rate is not _MISSING:
        data["output_usd_per_million"] = output_rate
    return data


def active_entry(**kwargs: object) -> dict:
    defaults = {"input_rate": 1.0, "output_rate": 2.0}
    defaults.update(kwargs)
    return model(ACTIVE, **defaults)


def write_config(
    path: Path, *, orchestrator: str = "active", mode: str = "auto", model_id: str | None = None
) -> bytes:
    data = {
        "schema_version": 1,
        "orchestrator": orchestrator,
        "worker": {"mode": mode, "model": model_id},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path.read_bytes()


@pytest.fixture()
def cfg(tmp_path: Path) -> Path:
    return tmp_path / ".tierly" / "config.json"


def test_config_path_is_home_relative(tmp_path: Path) -> None:
    assert route.CONFIG_RELATIVE == Path(".tierly") / "config.json"
    assert route.SCHEMA_VERSION == 1
    assert route.ALLOWED_EFFORTS == ("low", "medium")
    assert route.config_path(tmp_path) == tmp_path / ".tierly" / "config.json"
    first = route.default_config()
    assert first == {
        "schema_version": 1,
        "orchestrator": "active",
        "worker": {"mode": "auto", "model": None},
    }
    first["worker"]["mode"] = "pinned"
    assert route.default_config()["worker"]["mode"] == "auto"
    # resolve_route with home= stays under tmp_path and manual never writes.
    decision = route.resolve_route(
        ACTIVE, home=tmp_path, worker_model="prov-a/manual", effort="low"
    )
    assert decision["config_path"] == str(tmp_path / ".tierly" / "config.json")
    assert not (tmp_path / ".tierly" / "config.json").exists()


def test_first_run_auto_does_not_create_config(cfg: Path) -> None:
    catalog = [active_entry(), model(SMALL, input_rate=0.5, output_rate=1.0)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision == {
        "route": "auto",
        "worker_selected": True,
        "worker_ran": False,
        "worker_model": SMALL,
        "effort": "low",
        "fallback_reason": None,
        "config_path": str(cfg),
        "config_status": "absent",
    }
    assert not cfg.parent.exists()


def test_unavailable_saved_auto_selection_is_ignored(cfg: Path) -> None:
    raw = write_config(cfg, orchestrator=ACTIVE, mode="auto", model_id="prov-a/stale")
    catalog = [
        active_entry(),
        model("prov-a/stale", available=False),
        model(SMALL, input_rate=0.5, output_rate=1.0),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "auto"
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


def test_expensive_saved_auto_selection_is_ignored(cfg: Path) -> None:
    raw = write_config(cfg, mode="auto", model_id="prov-a/costly")
    catalog = [
        active_entry(),
        model("prov-a/costly", input_rate=2.0, output_rate=4.0),
        model(SMALL, input_rate=0.5, output_rate=1.0),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "auto"
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


def test_current_auto_selection_still_cheapest_leaves_bytes_unchanged(cfg: Path) -> None:
    cfg.parent.mkdir(parents=True, exist_ok=True)
    raw = b'{"schema_version":1,"orchestrator":"active","worker":{"mode":"auto","model":"prov-a/small"}}'
    cfg.write_bytes(raw)
    catalog = [
        active_entry(),
        model(SMALL, input_rate=0.5, output_rate=1.0),
        model("prov-a/other", input_rate=0.8, output_rate=1.5),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "auto"
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


def test_pinned_model_honored_even_with_cheaper_auto_and_bytes_unchanged(cfg: Path) -> None:
    raw = write_config(cfg, mode="pinned", model_id="prov-a/pinned")
    catalog = [
        active_entry(),
        model(
            "prov-a/pinned",
            input_rate=_MISSING,
            output_rate=_MISSING,
            efforts=("low",),
        ),
        model(SMALL, input_rate=0.01, output_rate=0.01),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision == {
        "route": "pinned",
        "worker_selected": True,
        "worker_ran": False,
        "worker_model": "prov-a/pinned",
        "effort": "low",
        "fallback_reason": None,
        "config_path": str(cfg),
        "config_status": "unchanged",
    }
    assert cfg.read_bytes() == raw


def test_one_run_manual_worker_never_writes_config(tmp_path: Path) -> None:
    catalog = [active_entry(), model("prov-a/manual", input_rate=0.5, output_rate=1.0)]

    absent = tmp_path / "absent" / ".tierly" / "config.json"
    decision = route.resolve_route(
        ACTIVE,
        config_file=absent,
        worker_model="prov-a/manual",
        effort="low",
        catalog=catalog,
    )
    assert decision["route"] == "manual"
    assert decision["worker_selected"] is True
    assert decision["worker_model"] == "prov-a/manual"
    assert decision["config_status"] == "absent"
    assert not absent.exists()

    auto_cfg = tmp_path / "auto" / ".tierly" / "config.json"
    before = write_config(auto_cfg, mode="auto", model_id="prov-a/old")
    decision = route.resolve_route(
        ACTIVE, config_file=auto_cfg, worker_model="prov-a/manual", effort="medium",
        catalog=catalog,
    )
    assert decision["route"] == "manual"
    assert decision["config_status"] == "unchanged"
    assert auto_cfg.read_bytes() == before

    pinned_cfg = tmp_path / "pinned" / ".tierly" / "config.json"
    before = write_config(pinned_cfg, mode="pinned", model_id=None)
    decision = route.resolve_route(
        ACTIVE, config_file=pinned_cfg, worker_model="prov-a/manual", effort="low",
        catalog=catalog,
    )
    assert decision["route"] == "manual"
    assert decision["worker_model"] == "prov-a/manual"
    assert decision["config_status"] == "unchanged"
    assert pinned_cfg.read_bytes() == before
    assert json.loads(pinned_cfg.read_text(encoding="utf-8"))["worker"]["model"] is None

    invalid_cfg = tmp_path / "invalid" / ".tierly" / "config.json"
    invalid_cfg.parent.mkdir(parents=True)
    invalid_cfg.write_text("{bad", encoding="utf-8")
    decision = route.resolve_route(
        ACTIVE, config_file=invalid_cfg, worker_model="prov-a/manual", effort="low"
    )
    assert decision["route"] == "manual"
    assert decision["worker_selected"] is True
    assert decision["config_status"] == "invalid"
    assert invalid_cfg.read_text(encoding="utf-8") == "{bad"


def test_pinned_missing_model_without_one_run_falls_back(cfg: Path) -> None:
    raw = write_config(cfg, mode="pinned", model_id=None)
    loaded = route.load_config(cfg)
    assert loaded["status"] == "valid"
    assert loaded["config"]["worker"]["model"] is None
    catalog = [active_entry(), model(SMALL)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "missing_worker_model"
    assert decision["worker_selected"] is False
    assert decision["worker_model"] is None
    assert decision["effort"] is None
    assert decision["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw

    manual_missing = route.resolve_route(
        ACTIVE, config_file=cfg, worker_model="   ", effort="low", catalog=catalog
    )
    assert manual_missing["fallback_reason"] == "missing_worker_model"
    assert manual_missing["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


INVALID_PAYLOADS = [
    "{not json",
    "[]",
    '"text"',
    json.dumps({"schema_version": True, "orchestrator": "active",
                "worker": {"mode": "auto", "model": None}}),
    json.dumps({"schema_version": 2, "orchestrator": "active",
                "worker": {"mode": "auto", "model": None}}),
    json.dumps({"schema_version": "1", "orchestrator": "active",
                "worker": {"mode": "auto", "model": None}}),
    json.dumps({"schema_version": 1, "orchestrator": "active",
                "worker": {"mode": "auto", "model": None}, "extra": 1}),
    json.dumps({"schema_version": 1, "orchestrator": "active"}),
    json.dumps({"schema_version": 1, "orchestrator": "", "worker": {"mode": "auto", "model": None}}),
    json.dumps({"schema_version": 1, "orchestrator": 7, "worker": {"mode": "auto", "model": None}}),
    json.dumps({"schema_version": 1, "orchestrator": "active", "worker": []}),
    json.dumps({"schema_version": 1, "orchestrator": "active",
                "worker": {"mode": "auto", "model": None, "extra": 1}}),
    json.dumps({"schema_version": 1, "orchestrator": "active",
                "worker": {"mode": "manual", "model": None}}),
    json.dumps({"schema_version": 1, "orchestrator": "active",
                "worker": {"mode": "auto", "model": ""}}),
    json.dumps({"schema_version": 1, "orchestrator": "active",
                "worker": {"mode": "auto", "model": 5}}),
]


@pytest.mark.parametrize("payload", INVALID_PAYLOADS)
def test_malformed_or_bad_schema_config_is_invalid_and_untouched(
    tmp_path: Path, payload: str
) -> None:
    cfg = tmp_path / "cfg" / "config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(payload, encoding="utf-8")
    before = cfg.read_bytes()
    loaded = route.load_config(cfg)
    assert loaded["status"] == "invalid"
    assert loaded["config"] is None
    assert loaded["error"]
    catalog = [active_entry(), model(SMALL)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "invalid_config"
    assert decision["config_status"] == "invalid"
    assert decision["worker_selected"] is False
    assert cfg.read_bytes() == before


def test_invalid_utf8_config_is_invalid_and_never_rewritten(tmp_path: Path) -> None:
    cfg = tmp_path / "cfg" / "config.json"
    cfg.parent.mkdir(parents=True)
    raw = (
        b'{"schema_version":1,"orchestrator":"active",'
        b'"worker":{"mode":"auto","model":null}}\xff\xfe'
    )
    cfg.write_bytes(raw)
    loaded = route.load_config(cfg)
    assert loaded["status"] == "invalid"
    assert loaded["config"] is None
    assert loaded["error"]
    catalog = [active_entry(), model(SMALL)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "invalid_config"
    assert decision["config_status"] == "invalid"
    assert decision["worker_selected"] is False
    assert decision["worker_ran"] is False
    assert cfg.read_bytes() == raw

    manual = route.resolve_route(
        ACTIVE, config_file=cfg, worker_model=SMALL, effort="low", catalog=catalog
    )
    assert manual["route"] == "manual"
    assert manual["worker_selected"] is True
    assert manual["worker_ran"] is False
    assert manual["worker_model"] == SMALL
    assert manual["config_status"] == "invalid"
    assert cfg.read_bytes() == raw


def test_one_run_worker_conflicting_with_existing_pin_falls_back_without_write(
    cfg: Path,
) -> None:
    raw = write_config(cfg, mode="pinned", model_id="prov-a/pinned")
    catalog = [
        active_entry(),
        model("prov-a/pinned"),
        model("prov-a/other"),
    ]
    conflict = route.resolve_route(
        ACTIVE, config_file=cfg, worker_model="prov-a/other", effort="low",
        catalog=catalog,
    )
    assert conflict == {
        "route": "fallback",
        "worker_selected": False,
        "worker_ran": False,
        "worker_model": None,
        "effort": None,
        "fallback_reason": "worker_pin_conflict",
        "config_path": str(cfg),
        "config_status": "unchanged",
    }
    assert cfg.read_bytes() == raw

    matching = route.resolve_route(
        ACTIVE, config_file=cfg, worker_model=" prov-a/pinned ", effort="low",
        catalog=catalog,
    )
    assert matching["route"] == "manual"
    assert matching["worker_selected"] is True
    assert matching["worker_ran"] is False
    assert matching["worker_model"] == "prov-a/pinned"
    assert matching["fallback_reason"] is None
    assert matching["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


def test_orchestrator_pin_mismatch_falls_back_without_write(cfg: Path) -> None:
    raw = write_config(cfg, orchestrator="orch/other", mode="auto", model_id=None)
    catalog = [active_entry(), model(SMALL)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "orchestrator_pin_mismatch"
    assert decision["config_status"] == "unchanged"
    assert decision["worker_selected"] is False
    assert cfg.read_bytes() == raw

    manual = route.resolve_route(
        ACTIVE, config_file=cfg, worker_model=SMALL, effort="low", catalog=catalog
    )
    assert manual["fallback_reason"] == "orchestrator_pin_mismatch"
    assert manual["config_status"] == "unchanged"
    assert cfg.read_bytes() == raw


def test_same_model_worker_rejected_for_manual_pinned_and_auto(tmp_path: Path) -> None:
    catalog = [active_entry(), model(SMALL)]

    absent = tmp_path / "manual" / "config.json"
    manual = route.resolve_route(
        ACTIVE, config_file=absent, worker_model=ACTIVE, effort="low", catalog=catalog
    )
    assert manual["route"] == "fallback"
    assert manual["fallback_reason"] == "same_model_worker"
    assert manual["config_status"] == "absent"
    assert not absent.exists()

    pinned = tmp_path / "pinned" / "config.json"
    raw = write_config(pinned, mode="pinned", model_id=ACTIVE)
    decision = route.resolve_route(
        ACTIVE, config_file=pinned, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["fallback_reason"] == "same_model_worker"
    assert decision["config_status"] == "unchanged"
    assert pinned.read_bytes() == raw

    auto = tmp_path / "auto" / "config.json"
    decision = route.resolve_route(
        ACTIVE,
        config_file=auto,
        effort="low",
        catalog=[active_entry()],
        **WORKLOAD,
    )
    assert decision["fallback_reason"] == "same_model_worker"
    assert decision["config_status"] == "absent"
    assert not auto.exists()


@pytest.mark.parametrize(
    "catalog",
    [
        [active_entry()],
        [active_entry(), model("prov-a/pinned", available=False)],
        [active_entry(), model("prov-a/pinned", permitted=False)],
    ],
    ids=["absent", "available-false", "permitted-false"],
)
def test_pinned_unavailable_or_unpermitted_worker_rejected(
    cfg: Path, catalog: list[dict]
) -> None:
    raw = write_config(cfg, mode="pinned", model_id="prov-a/pinned")
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "worker_unavailable"
    assert decision["config_status"] == "unchanged"
    assert decision["worker_selected"] is False
    assert cfg.read_bytes() == raw

    manual_cfg = cfg.parent / "manual" / "config.json"
    manual = route.resolve_route(
        ACTIVE, config_file=manual_cfg, worker_model="prov-a/pinned", effort="low",
        catalog=catalog,
    )
    assert manual["fallback_reason"] == "worker_unavailable"
    assert manual["config_status"] == "absent"
    assert not manual_cfg.exists()


@pytest.mark.parametrize(
    ("available", "permitted"),
    [
        (_MISSING, _MISSING),
        (_MISSING, True),
        (True, _MISSING),
    ],
    ids=["both-missing", "available-missing", "permitted-missing"],
)
def test_auto_candidate_missing_availability_or_permission_evidence_is_unusable(
    cfg: Path, available: object, permitted: object
) -> None:
    catalog = [
        active_entry(),
        model(SMALL, input_rate=0.5, output_rate=1.0,
              available=available, permitted=permitted),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "worker_unavailable"
    assert decision["worker_selected"] is False
    assert decision["config_status"] == "absent"
    assert not cfg.exists()


@pytest.mark.parametrize(
    ("available", "permitted"),
    [
        (False, True),
        (True, False),
        (False, False),
        ("true", "true"),
        (1, 1),
    ],
    ids=["available-false", "permitted-false", "both-false", "strings", "ints"],
)
def test_auto_candidate_explicit_non_true_availability_or_permission_is_unusable(
    cfg: Path, available: object, permitted: object
) -> None:
    catalog = [
        active_entry(),
        model(SMALL, available=available, permitted=permitted),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "worker_unavailable"
    assert decision["worker_selected"] is False
    assert decision["config_status"] == "absent"
    assert not cfg.exists()


@pytest.mark.parametrize("flag", ["available", "permitted"])
@pytest.mark.parametrize("manual", [False, True])
def test_catalog_filtered_cannot_override_explicit_denial(
    cfg: Path, flag: str, manual: bool,
) -> None:
    candidate = model(SMALL)
    candidate[flag] = False
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, catalog=[active_entry(), candidate],
        catalog_filtered=True, worker_model=SMALL if manual else None, **WORKLOAD,
    )
    assert decision["fallback_reason"] == "worker_unavailable"
    assert decision["worker_selected"] is False
    assert not cfg.exists()


@pytest.mark.parametrize("mode", ["auto", "manual", "pinned"])
@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_worker_ids_cannot_mask_a_catalog_denial(cfg: Path, mode: str, reverse: bool) -> None:
    raw = write_config(cfg, mode="pinned", model_id=SMALL) if mode == "pinned" else None
    alternatives = [model(SMALL), model(SMALL, permitted=False, provider="other-provider")]
    if reverse:
        alternatives.reverse()
    decision = route.resolve_route(ACTIVE, config_file=cfg, catalog=[active_entry(), *alternatives],
                                   catalog_filtered=True, worker_model=SMALL if mode == "manual" else None,
                                   **WORKLOAD)
    assert decision["fallback_reason"] == "worker_unavailable"
    assert not decision["worker_selected"]
    assert (cfg.read_bytes() if cfg.exists() else None) == raw


def test_auto_cannot_price_against_duplicate_active_rows(cfg: Path) -> None:
    decision = route.resolve_route(ACTIVE, config_file=cfg,
                                   catalog=[active_entry(), active_entry(input_rate=8.0), model(SMALL)],
                                   **WORKLOAD)
    assert decision["fallback_reason"] == "active_model_unavailable"
    assert not cfg.exists()


@pytest.mark.parametrize("eligible", [_MISSING, False, None, "true", 1])
def test_auto_needs_explicit_task_eligibility(cfg: Path, eligible: object) -> None:
    entry = model(SMALL, eligible=eligible, available=_MISSING, permitted=_MISSING)
    decision = route.resolve_route(ACTIVE, config_file=cfg, catalog=[active_entry(), entry],
                                   catalog_filtered=True, **WORKLOAD)
    assert decision["fallback_reason"] == "worker_task_eligibility_unavailable"
    assert not cfg.exists()


def test_auto_ignores_cheapest_model_if_not_qualified_for_task(cfg: Path) -> None:
    catalog = [active_entry(), model(SMALL),
               model("prov-a/cheaper", input_rate=0.01, output_rate=0.02, eligible=False)]
    decision = route.resolve_route(ACTIVE, config_file=cfg, catalog=catalog, **WORKLOAD)
    assert decision["worker_model"] == SMALL
    assert not cfg.exists()


@pytest.mark.parametrize("active_rate, tokens", [(10**400, 100), (1.0, 10**400), (1e308, 10**20)])
def test_auto_unrepresentable_estimate_falls_back(cfg: Path, active_rate: int | float, tokens: int) -> None:
    catalog = [active_entry(input_rate=active_rate), model(SMALL)]
    decision = route.resolve_route(ACTIVE, config_file=cfg, catalog=catalog,
                                   expected_input_tokens=tokens, expected_output_tokens=1)
    assert decision["fallback_reason"] == "pricing_unavailable"
    assert not cfg.exists()


def test_catalog_filtered_host_guarantee_allows_missing_flags(cfg: Path) -> None:
    catalog = [
        model(ACTIVE, input_rate=1.0, output_rate=2.0,
              available=_MISSING, permitted=_MISSING),
        model(SMALL, input_rate=0.5, output_rate=1.0,
              available=_MISSING, permitted=_MISSING),
    ]
    decision = route.resolve_route(
        ACTIVE,
        config_file=cfg,
        effort="low",
        catalog=catalog,
        catalog_filtered=True,
        **WORKLOAD,
    )
    assert decision["route"] == "auto"
    assert decision["worker_selected"] is True
    assert decision["worker_ran"] is False
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "absent"
    assert not cfg.exists()

    manual_cfg = cfg.parent / "manual" / "config.json"
    manual = route.resolve_route(
        ACTIVE,
        config_file=manual_cfg,
        worker_model=SMALL,
        effort="low",
        catalog=catalog,
        catalog_filtered=True,
    )
    assert manual["route"] == "manual"
    assert manual["worker_selected"] is True
    assert manual["worker_ran"] is False
    assert manual["worker_model"] == SMALL
    assert manual["config_status"] == "absent"
    assert not manual_cfg.exists()

    rejected_cfg = cfg.parent / "rejected" / "config.json"
    rejected = route.resolve_route(
        ACTIVE, config_file=rejected_cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert rejected["route"] == "fallback"
    assert rejected["fallback_reason"] == "worker_unavailable"
    assert rejected["worker_selected"] is False
    assert rejected["config_status"] == "absent"
    assert not rejected_cfg.exists()


@pytest.mark.parametrize(
    ("input_rate", "output_rate"),
    [
        (_MISSING, _MISSING),
        (None, 2.0),
        (1.0, None),
        (0, 2.0),
        (1.0, 0),
        (-1.0, 2.0),
        (1.0, -0.5),
        (True, 2.0),
        ("1.0", 2.0),
    ],
    ids=["missing", "none-input", "none-output", "zero-input", "zero-output",
         "negative-input", "negative-output", "bool", "string"],
)
def test_active_unknown_price_is_pricing_unavailable_and_never_treated_free(
    cfg: Path, input_rate: object, output_rate: object
) -> None:
    catalog = [
        active_entry(input_rate=input_rate, output_rate=output_rate),
        model(SMALL, input_rate=0.5, output_rate=1.0),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "pricing_unavailable"
    assert decision["config_status"] == "absent"
    assert decision["worker_selected"] is False
    assert not cfg.exists()


@pytest.mark.parametrize(
    ("input_rate", "output_rate"),
    [
        (0, 0),
        (0, 1.0),
        (1.0, 0),
        (-1.0, 1.0),
        (None, 1.0),
        (_MISSING, 1.0),
        (1.0, _MISSING),
    ],
    ids=["zeroes", "zero-input", "zero-output", "negative", "none", "missing-input",
         "missing-output"],
)
def test_candidate_unknown_price_not_treated_free(
    cfg: Path, input_rate: object, output_rate: object
) -> None:
    catalog = [
        active_entry(),
        model(SMALL, input_rate=input_rate, output_rate=output_rate),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["fallback_reason"] == "pricing_unavailable"
    assert decision["config_status"] == "absent"
    assert not cfg.exists()


def test_placeholder_zero_candidate_ignored_when_real_cheaper_exists(cfg: Path) -> None:
    catalog = [
        active_entry(),
        model("prov-a/zero", input_rate=0, output_rate=0),
        model(SMALL, input_rate=0.5, output_rate=1.0),
    ]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "auto"
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "absent"
    assert not cfg.exists()


def test_equal_or_more_expensive_auto_worker_is_not_selected(cfg: Path) -> None:
    for idx, (input_rate, output_rate) in enumerate([(1.0, 2.0), (2.0, 4.0)]):
        path = cfg.parent / str(idx) / "config.json"
        catalog = [
            active_entry(),
            model(SMALL, input_rate=input_rate, output_rate=output_rate),
        ]
        decision = route.resolve_route(
            ACTIVE, config_file=path, effort="low", catalog=catalog, **WORKLOAD
        )
        assert decision["route"] == "fallback"
        assert decision["fallback_reason"] == "no_cheaper_worker"
        assert decision["config_status"] == "absent"
        assert not path.exists()


def test_unsupported_effort_never_upgrades_or_writes(cfg: Path) -> None:
    catalog = [active_entry(), model(SMALL, efforts=("medium",))]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "unsupported_effort"
    assert decision["config_status"] == "absent"
    assert not cfg.exists()

    medium = route.resolve_route(
        ACTIVE, config_file=cfg, effort="medium", catalog=catalog, **WORKLOAD
    )
    assert medium["route"] == "auto"
    assert medium["worker_model"] == SMALL
    assert medium["effort"] == "medium"

    invalid_cfg = cfg.parent / "invalid" / "config.json"
    for effort in ("high", "xhigh", "", "LOW"):
        manual = route.resolve_route(
            ACTIVE, config_file=invalid_cfg, worker_model=SMALL, effort=effort,
            catalog=catalog,
        )
        assert manual["fallback_reason"] == "unsupported_effort"
        assert manual["config_status"] == "absent"
        auto = route.resolve_route(
            ACTIVE, config_file=invalid_cfg, effort=effort, catalog=catalog, **WORKLOAD
        )
        assert auto["fallback_reason"] == "unsupported_effort"
        assert not invalid_cfg.exists()

    pinned = cfg.parent / "pinned" / "config.json"
    raw = write_config(pinned, mode="pinned", model_id=SMALL)
    decision = route.resolve_route(
        ACTIVE, config_file=pinned, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["fallback_reason"] == "unsupported_effort"
    assert decision["config_status"] == "unchanged"
    assert pinned.read_bytes() == raw


def test_other_provider_cheaper_model_ignored(cfg: Path) -> None:
    cross = model("prov-b/tiny", provider="prov-b", input_rate=0.001, output_rate=0.001)
    same = model(SMALL, input_rate=0.5, output_rate=1.0)
    catalog = [active_entry(), cross, same]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **WORKLOAD
    )
    assert decision["route"] == "auto"
    assert decision["worker_model"] == SMALL
    assert decision["config_status"] == "absent"
    assert not cfg.exists()

    only_cross_cfg = cfg.parent / "only-cross" / "config.json"
    decision = route.resolve_route(
        ACTIVE, config_file=only_cross_cfg, effort="low",
        catalog=[active_entry(), cross], **WORKLOAD,
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "same_model_worker"
    assert decision["config_status"] == "absent"
    assert not only_cross_cfg.exists()


@pytest.mark.parametrize("first_run", [True, False])
def test_auto_route_never_overwrites_concurrent_pins(cfg, monkeypatch, first_run):
    if not first_run:
        write_config(cfg, model_id="prov-a/stale")
    original = route.load_config

    def read_then_pin(path):
        snapshot = original(path)
        write_config(cfg, orchestrator=ACTIVE, mode="pinned", model_id="prov-a/user-pin")
        return snapshot

    with monkeypatch.context() as mp:
        mp.setattr(route, "load_config", read_then_pin)
        decision = route.resolve_route(ACTIVE, config_file=cfg,
                                       catalog=[active_entry(), model(SMALL)], **WORKLOAD)
        assert decision["worker_model"] == SMALL

    saved = route.load_config(cfg)["config"]
    assert saved["orchestrator"] == ACTIVE
    assert saved["worker"] == {"mode": "pinned", "model": "prov-a/user-pin"}
    assert route.resolve_route(ACTIVE, config_file=cfg)["worker_model"] == "prov-a/user-pin"


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"expected_input_tokens": 100},
        {"expected_output_tokens": 100},
        {"expected_input_tokens": True, "expected_output_tokens": 100},
        {"expected_input_tokens": 100, "expected_output_tokens": False},
        {"expected_input_tokens": -1, "expected_output_tokens": 100},
        {"expected_input_tokens": 100, "expected_output_tokens": -5},
        {"expected_input_tokens": 1.5, "expected_output_tokens": 100},
        {"expected_input_tokens": "100", "expected_output_tokens": 100},
    ],
    ids=["missing", "missing-output", "missing-input", "bool-input", "bool-output",
         "negative-input", "negative-output", "float-input", "string-input"],
)
def test_workload_unknown_falls_back_without_write(cfg: Path, overrides: dict) -> None:
    catalog = [active_entry(), model(SMALL)]
    decision = route.resolve_route(
        ACTIVE, config_file=cfg, effort="low", catalog=catalog, **overrides
    )
    assert decision["route"] == "fallback"
    assert decision["fallback_reason"] == "workload_unknown"
    assert decision["config_status"] == "absent"
    assert decision["worker_selected"] is False
    assert not cfg.exists()


def test_auto_catalog_and_active_model_failures(tmp_path: Path) -> None:
    missing_cfg = tmp_path / "missing" / "config.json"
    for catalog in (None, []):
        decision = route.resolve_route(
            ACTIVE, config_file=missing_cfg, effort="low", catalog=catalog, **WORKLOAD
        )
        assert decision["fallback_reason"] == "model_discovery_unavailable"
        assert decision["config_status"] == "absent"
        assert not missing_cfg.exists()

    unavailable_cfg = tmp_path / "unavailable" / "config.json"
    decision = route.resolve_route(
        ACTIVE,
        config_file=unavailable_cfg,
        effort="low",
        catalog=[model("prov-a/other")],
        **WORKLOAD,
    )
    assert decision["fallback_reason"] == "active_model_unavailable"
    assert decision["config_status"] == "absent"
    assert not unavailable_cfg.exists()


def test_format_report_failure_and_cancelled_usage_unknown_and_no_retry(
    tmp_path: Path,
) -> None:
    decision = route.resolve_route(
        ACTIVE,
        config_file=tmp_path / ".tierly" / "config.json",
        worker_model=SMALL,
        effort="low",
    )
    assert decision["route"] == "manual"
    failed = route.format_report(decision, status="failed", worker_ran=True)
    assert failed == {
        "route": "manual",
        "worker_selected": True,
        "worker_ran": True,
        "worker_model": None,
        "effort": None,
        "status": "failed",
        "fallback_reason": None,
        "usage": "unknown",
        "retry": False,
    }
    usage = {"input_tokens": 10, "output_tokens": 5}
    cancelled = route.format_report(
        decision, status="cancelled", worker_ran=True, usage=usage, worker_model="prov-a/override",
        effort="medium",
    )
    assert cancelled == {
        "route": "manual",
        "worker_selected": True,
        "worker_ran": True,
        "worker_model": "prov-a/override",
        "effort": "medium",
        "status": "cancelled",
        "fallback_reason": None,
        "usage": usage,
        "retry": False,
    }
    assert cancelled["usage"] is usage
    fallback_decision = {
        "route": "fallback",
        "worker_selected": False,
        "worker_ran": False,
        "worker_model": None,
        "effort": None,
        "fallback_reason": "pricing_unavailable",
        "config_path": "unused",
        "config_status": "absent",
    }
    not_run = route.format_report(fallback_decision, status="not_dispatched", worker_ran=False)
    assert not_run == {
        "route": "fallback",
        "worker_selected": False,
        "worker_ran": False,
        "worker_model": None,
        "effort": None,
        "status": "not_dispatched",
        "fallback_reason": "pricing_unavailable",
        "usage": "unknown",
        "retry": False,
    }


@pytest.mark.parametrize("status", ["failed", "cancelled", "denied"])
def test_unsuccessful_status_does_not_prove_dispatch(status: str, tmp_path: Path) -> None:
    decision = route.resolve_route(ACTIVE, config_file=tmp_path / "config.json", worker_model=SMALL)
    before = route.format_report(decision, status=status, worker_ran=False)
    assert before["worker_selected"] is True and before["worker_ran"] is False
    assert before["worker_model"] is None and before["effort"] is None
    after = route.format_report(decision, status=status, worker_ran=True, worker_model=SMALL)
    assert after["worker_ran"] is True and after["worker_model"] == SMALL


@pytest.mark.parametrize(("status", "ran", "reason"), [
    ("ok", False, "contradicts"),
    ("not_dispatched", True, "contradicts"),
    ("denied", None, "confirmed"),
    ("unknown", False, "invalid worker status"),
])
def test_report_rejects_inconsistent_or_missing_dispatch(
    status: str, ran: bool | None, reason: str,
) -> None:
    with pytest.raises(ValueError, match=reason):
        route.format_report({}, status=status, worker_ran=ran)


@pytest.mark.parametrize("details", [{"worker_model": SMALL}, {"effort": "low"}, {"usage": {}}])
def test_report_rejects_actual_details_for_a_worker_that_did_not_run(details: dict) -> None:
    with pytest.raises(ValueError, match="require dispatch"):
        route.format_report({}, status="denied", worker_ran=False, **details)


def test_skill_and_reference_document_s3_routing_basics() -> None:
    skill = (REPO / "skills" / "tierly" / "SKILL.md").read_text(encoding="utf-8")
    reference = (
        REPO / "skills" / "tierly" / "references" / "config-and-routing.md"
    ).read_text(encoding="utf-8")
    for text in (skill, reference):
        assert "~/.tierly/config.json" in text
        assert "schema_version" in text
        assert "pinned" in text
        assert "auto" in text
        assert "unknown" in text
    for phrase in (
        "invalid_config",
        "orchestrator_pin_mismatch",
        "unsupported_effort",
        "references/config-and-routing.md",
        "scripts/route.py",
        "not zero",
        "config reads or writes",
        "worker_pin_conflict",
        "worker_selected",
        "worker_ran",
        "catalog_filtered",
        "available: true",
        "permitted: true",
    ):
        assert phrase in skill or phrase in reference
    assert "schema_version" in reference and "1" in reference
    assert "invalid utf-8" in skill.lower()
    assert "invalid utf-8" in reference.lower()
    assert "calling the routing helper" in reference.lower()
    assert "it is not proof a worker ran" in reference.lower()
