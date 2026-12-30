# Tierly config and routing

Tierly keeps one optional, user-owned config file at `~/.tierly/config.json`.
`~` means the user's home directory on every supported operating system, so
the file is `.tierly/config.json` relative to home. Keep it free of secrets.

## First-run example

```json
{
  "schema_version": 1,
  "orchestrator": "active",
  "worker": { "mode": "auto", "model": null }
}
```

## Schema rules

- Top-level keys are exactly `schema_version` (`1`), `orchestrator`, and
  `worker`. Worker keys are exactly `mode` (`"auto"` or `"pinned"`) and `model`
  (null or a non-empty model ID string).
- `orchestrator` defaults to `"active"`. An explicit model ID is a pin, not
  permission to switch the chat. If it differs from the active model, ask the
  user to select it and rerun; never switch the active chat.
- `worker.mode: "pinned"` uses `worker.model` and never replaces it. A one-run
  worker model supplied by the user can fill a missing pin for that run without
  overwriting the file. A one-run model that matches the existing pin is allowed
  on the manual path. A one-run model that conflicts with an existing pin falls
  back with `worker_pin_conflict`. Without one, a missing pin falls back with
  `missing_worker_model`.
- A one-run worker model selects the manual route for that invocation only and
  never writes the config file.
- Malformed JSON, invalid UTF-8, wrong schema, or a wrong schema version is
  reported as invalid and never rewritten. Pins are never overwritten. Invalid
  config makes automatic routing fall back with `invalid_config` and never
  writes; a one-run manual route may still proceed for that run, keeps
  `config_status: "invalid"`, and never writes the file.
- In `auto` mode, Tierly uses the host catalog to pick a distinct model on the
  active provider with the lowest known expected cost among workers qualified
  for the task. Cross-provider models are ignored unless the user explicitly
  selects one. The choice lasts for that invocation only. Legacy `worker.model`
  values in `auto` mode are ignored. The router never creates or updates this
  file. To save preferences, create or edit it separately from a task run.

## Catalog entry shape

The host catalog is a list of objects shaped like:

```json
{
  "id": "provider/model-small",
  "provider": "provider",
  "input_usd_per_million": 0.25,
  "output_usd_per_million": 1.0,
  "efforts": ["low", "medium"],
  "available": true,
  "permitted": true,
  "task_eligible": true
}
```

A catalog entry is usable only when it explicitly reports `available: true` and
`permitted: true`. Omitted, false, or non-boolean flags are not usable and are
never treated as true. The one exception is an explicit host guarantee: pass
`catalog_filtered=True` only when the host already filtered the catalog it
supplied to available and permitted models, in which case those flags are not
required. Explicit denials and non-boolean flags still block the entry. Duplicate model IDs
are ambiguous: the router does not use any of those rows for worker selection or pricing. Both
input and output prices must be finite positive numbers. Missing, null, zero,
negative, non-numeric, or unrepresentable rates are unknown, not free.

Automatic worker selection also requires `task_eligible: true`, based on trusted
host evidence or a caller-supplied set of models already verified for this task
and effort. Do not derive it from a model name, price, default status, or an
availability flag. `catalog_filtered=True` is not a task-eligibility guarantee.
If eligibility is unknown, use an explicit worker selection or stay on the active
model when permitted. Manual and pinned routes still require the host to confirm
that the requested workflow is supported before dispatch.

## Effort and routing limits

- Supported efforts are `low` and `medium` only. Never silently upgrade to a
  higher effort or to a model that only supports another effort. An unsupported
  effort falls back with `unsupported_effort`.
- If discovery or pricing is unavailable, report the limit and use the manual
  path or stay on the active model. Never guess that a
  model is cheaper.
- Keep tiny, sensitive, ambiguous, or judgment-heavy tasks on the orchestrator.
  Batch related work and skip delegation when overhead is likely to erase
  savings.
- Use no automatic retries.

## Fallback reasons

`invalid_config`, `orchestrator_pin_mismatch`, `worker_pin_conflict`,
`missing_worker_model`, `same_model_worker`, `worker_unavailable`,
`unsupported_effort`, `model_discovery_unavailable`, `workload_unknown`,
`active_model_unavailable`, `worker_task_eligibility_unavailable`,
`pricing_unavailable`, `no_cheaper_worker`.

## Calling the routing helper

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path("skills/tierly/scripts").resolve()))
import route

# Call only after explicit activation and the host capability check.
decision = route.resolve_route(
    active_model="provider/orchestrator-model",
    config_file=Path.home() / ".tierly" / "config.json",
    worker_model="provider/worker-model",  # optional one-run manual model
    effort="low",
    catalog=[
        {
            "id": "provider/worker-model",
            "provider": "provider",
            "input_usd_per_million": 0.25,
            "output_usd_per_million": 1.0,
            "efforts": ["low", "medium"],
            "available": True,
            "permitted": True,
        }
    ],
    catalog_filtered=False,
    expected_input_tokens=12000,
    expected_output_tokens=2000,
)

# Example: the host rejected the call before any worker ran.
report = route.format_report(decision, status="denied", worker_ran=False)
```

`resolve_route` is selection only: it reads config and decides a route without
writing config or dispatching a worker. A routing
decision with `worker_selected: true` and `worker_ran: false` only means a model
was selected; it is not proof a worker ran. Actual dispatch, status, and usage
come separately from the host's native single-call facility, and the outcome is
recorded after it returns through `format_report` or the host result.

## Report fields

`resolve_route` returns `route`, `worker_selected`, `worker_ran`,
`worker_model`, `effort`, `fallback_reason`, `config_path`, and `config_status`.
`format_report` requires the host-confirmed `worker_ran` boolean and `status`.
Use `not_dispatched` when no call was attempted. A `failed`, `cancelled`, or
`denied` result can occur before or after a worker starts, so its status alone
cannot establish dispatch. If the host cannot confirm dispatch, report it as
unknown instead of calling `format_report`. Pass only the actual model, effort,
and usage reported by the host, when known; the helper does not fill these in
from the selection. Missing usage is `"unknown"`, not zero. Do not present a
worker-only cost estimate as total savings.

## Executable reference

`skills/tierly/scripts/route.py` is a standard-library-only executable reference
for config validation and route selection. It is not a custom model client or a
worker dispatcher. Hosts that cannot run Python apply the same rules manually.
