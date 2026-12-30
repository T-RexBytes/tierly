# Paired benchmark procedure

This prepares a paired comparison of the current Tierly skill with and without Tierly. It
reuses the existing fixtures, task checks, and reference overlays. It does not name or require
a specific harness: use any compatible host integration that can run the same task, active
model, effort, and permissions for both variants.

Live runs need explicit spend approval. Start on Windows after a real worker has made scoped
edits and run an approved test. Use the same master in both variants; only the baseline runs
it alone. Do not count a proposal-only run as proof of worker execution. No live result or
savings claim is recorded here yet. The retired pilot is summarized in the [README](../README.md).

## Frozen task set

`paired_tasks.json` is frozen before collecting costs. Do not change its task files, fixtures,
checks, or membership between paired runs.

| Task | Role | Fixture | Check | Expected result |
|---|---|---|---|---|
| T04 | Tiny lookup rename | `fixtures/inventory` | `checks/check_t04.py` (hidden tests) | Check passes; Tierly skips delegation for this tiny task |
| T03 | Bounded delegation | `fixtures/inventory` | `checks/check_t03.py` | Check passes; read-heavy architecture document |
| T09 | Large code change with hidden check | `fixtures/inventory` | `checks/check_t09.py` (hidden tests) | Check passes; large enough to test whether delegation pays for itself |

The check scripts compare against the unchanged fixture and run their hidden tests where
present. The reference overlays under `reference/T04`, `reference/T03`, and `reference/T09`
prove the checks are satisfiable.

## Controls and run order

Each pair uses the same:

- host integration and version;
- active model and active effort;
- permissions and allowed tools;
- underlying task text and its hash;
- fixture and task check, each run from a new copy in a fresh session.

Use a documented initial config state for every treatment run. Do not change your personal
config just to run the comparison; use a disposable test environment.

Use the exact `prompt` from the task JSON. Apply Tierly only to the treatment:

| Variant | Actual request |
|---|---|
| `without_tierly` | Send the task verbatim, with no Tierly skill available. |
| `with_tierly` | Load Tierly and send `Use Tierly: ` followed by the verbatim task. |

Run at least three pairs per task. Pair order alternates deterministically:

- pair 1: `without_tierly`, then `with_tierly`;
- pair 2: `with_tierly`, then `without_tierly`;
- pair 3: `without_tierly`, then `with_tierly`;
- pair 4 repeats pair 2's order, and so on.

To avoid any accidental model call, use the preview commands first:

```bash
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
python benchmarks/paired_benchmark.py --dry-run --pairs 4
```

The dry run prints the frozen tasks, expected results, alternating order, and record contract.
It launches no model and needs no particular harness.

## Record fields

Record one JSON object per run in JSONL. Keep actual dispatch separate from the routing
decision; a routing selection is not proof that a worker ran.

| Field | Purpose |
|---|---|
| `task`, `variant`, `pair`, `position` | Frozen task ID, variant, pair number, and 1/2 position in the pair |
| `host`, `active_model`, `effort`, `permissions` | Equal controls for both variants in a pair |
| `command`, `task_prompt_sha256`, `request_sha256` | Actual command and hashes of the verbatim task and the actual request, encoded as UTF-8 |
| `routing_decision` | `route`, `worker_selected`, `worker_model`, `effort`, `fallback_reason` |
| `actual_dispatch` | `worker_ran`, actual `worker_model` and `effort`, and `status` (`ok`, `failed`, `cancelled`, `denied`, or `not_dispatched`) |
| `parent_usage` | Parent `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens` |
| `worker_usage` | Worker usage with the same fields, or null if no worker ran or usage is unknown |
| `failure` | Null on success, otherwise the observed failure category or message |
| `latency_s` | Wall latency in seconds, or null when unknown |
| `total_estimated_cost_usd` | Total estimated cost for parent and worker usage, or null when usage or pricing is unknown |
| `check_passed`, `passed` | Fixture check result and final verdict; a run passes only with a successful host run and passing check |

Missing token counts, cache counts, latency, or pricing are recorded as `null` (unknown), not
zero. Do not substitute a placeholder zero for missing pricing or usage. A run with unknown
cost still counts in the pass-rate denominator. Cost means use only pairs with known totals on
both sides and are reported per task. If any run cost is unknown, the comparison is inconclusive.

The record template is printed by `python benchmarks/paired_benchmark.py --dry-run`, including
the empty shapes for `routing_decision`, `actual_dispatch`, and both usage objects. For a
worker that did not run, preserve the routing decision but set `actual_dispatch.worker_ran`
to `false` and leave actual model, effort, and worker usage null. Use `not_dispatched` when
no call was attempted, or the observed status for a failure, cancellation, or denial before
dispatch. Do not guess whether it ran if host evidence is missing.

## Collecting and checking results

1. Run the preview steps above and keep the printed schedule.
2. With spend approval, use the chosen compatible host integration for every pair. Launch each
   scheduled run in order, recording the exact command, controls, routing decision, actual
   dispatch, parent and worker usage including cache usage, failures, latency, total estimated
   cost, and check result in one JSONL row per run. Run the frozen check script as
   `python <check-script> <run-directory> benchmarks/fixtures/inventory` from the repository root.
   Use host records for actual dispatch, not a
   model's self-report. Keep raw logs local and redact sensitive command arguments.
3. Validate and summarize offline; this makes no model calls:

   ```bash
   python benchmarks/paired_benchmark.py --records results.jsonl
   ```

   Validation checks the frozen prompts and task IDs, alternating pair order, equal controls,
   and consistency of run outcomes. Exit 1 means invalid records; exit 2 means the file or
   arguments could not be read; exit 3 means incomplete coverage, unknown costs, or a deviation
   from the expected dispatch pattern. Exit 0 is not a release verdict; apply the checks below.
   Record which rates and date you used. If the host total already includes the worker,
   do not add that worker cost again.

## Gate and limits

T04 must skip delegation. Each T03 and T09 treatment must show a real worker call, not
just a selection or fallback; failed calls still count in costs and quality grading. Confirm
scoped worker execution separately using host evidence. Compare pass rates per task and look
for critical regressions. For T03, read both
outputs against the source to confirm that each module's role and dependencies are accurate;
the automatic check only screens for structural errors and obvious false claims.

A savings release requires at least three complete pairs for every frozen task, no loss of
passes by task class, no critical regressions, and at least 15% lower mean total estimated
cost on the preselected delegation workloads. Include parent planning and review. Do not make
a claim from partial, unknown, or unmatched data. Live checks still need explicit spend approval.
