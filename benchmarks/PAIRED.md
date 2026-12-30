# Paired benchmark procedure

This prepares a paired comparison of the current Tierly skill with and without Tierly. It
reuses the existing fixtures, task checks, and reference overlays. It does not name or require
a specific harness: use any compatible host integration that can run the same task, active
model, effort, and permissions for both variants.

Live runs need explicit spend approval. Start on Windows after a real worker has made scoped
edits and run an approved test. Use the same master in both variants; only the baseline runs
it alone. Do not count a proposal-only run as proof of worker execution. No live result or
savings claim is recorded here yet. The solo baseline is intentional; this study cannot
establish an advantage over a plain harness that already delegates. For that question see
[the separate stock-native comparison](native_default/README.md).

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

## Native Windows replay (no model)

On Windows with Codex CLI 0.180.0, Python, and `requirements-dev.txt` installed, give the
replay an existing directory for new disposable cases:

```powershell
python benchmarks/windows_replay.py --parent $env:TEMP
```

The replay runs both the untouched fixture and the trusted reference overlay for each frozen
task. It uses an empty Codex home and dispatches no model. The permitted edits are the two
lookup files for T04, only `docs/ARCHITECTURE.md` for T03, and `inventory/store.py`,
`tests/test_reservations.py`, and `docs/RESERVATIONS.md` for T09. New files are created
exclusively, not overwritten. The fixed grader uses an independent read-only snapshot,
a read-only submission, and disposable scratch. The replay checks file denials in both
parent and child processes, checks that children cannot reach a live host-loopback socket,
and verifies grading-process-tree cancellation. Cases and JSON receipts are local evidence;
these are controls, not cost runs. Delete the disposable copies when no longer needed.
This does not change the [one-file preview integration](../integrations/windows/README.md).

## Experimental matched Windows runner

First pass the no-model replay. The matched runner starts one fresh case per explicit command.
Both variants use the same scope, fixed check, `low` master effort, and first user request
(up to the Tierly activation prefix). Only treatment attaches the skill. For T04, both
variants edit and check in the master. For T03/T09, only the treatment routes those actions
through the explicitly pinned worker. The master still reviews the resulting files. The
runner verifies child denials and cancellation before any turn and logs the actual actor for
each action. Grader output is retained locally but hidden from both models.

```powershell
python benchmarks/windows_run.py --subscription --parent $env:TEMP --task T03 --pair 1 --variant without_tierly --master $master
python benchmarks/windows_run.py --subscription --parent $env:TEMP --task T03 --pair 1 --variant with_tierly --master $master --worker $worker
```

Use an existing ChatGPT subscription, not an API key. The host requires at least 40% of
the five-hour window remaining. The observed-token stop is still active; it is not a billing
limit. The runner writes `record.json` and `host.json` into each printed case folder, even
when the model fails. Keep those folders local and in run order. Do not retry or swap in a
passing result. Calibration runs must remain separate from a predeclared comparison.

Use `windows_evidence.py` to verify the folders and convert native usage to dated
**standard short-context API equivalents**, not subscription charges. A `rates.json` snapshot
must have `basis: "standard-short-api-equivalent"`, the observation `date` (`YYYY-MM-DD`),
an HTTPS `source`, a `short_context_limit`, and `models` mapping each exact model ID to
positive `input`, `cached_input`, and `output` prices in USD per million tokens. Verify the
published tier and date yourself; the collector downloads nothing. Turns with missing final
usage, missing rates, unqualified cache-write rates, or ambiguous context tiers stay unpriced.

```powershell
python benchmarks/windows_evidence.py --rates rates.json <case-folder-1> <case-folder-2> ...
```

Save the collector's stdout as UTF-8 JSONL and pass it to the offline validator. The collector
verifies receipts, run order, and unique native turns. It does not replace source review or
guarantee that a model did not make a semantic error. If the grader needs correction during
calibration, keep the original records, freeze the corrected version before formal runs, and
do not mix the grader revisions in one comparison.

## Record fields

Record one JSON object per run in JSONL. Keep actual dispatch separate from the routing
decision; a routing selection is not proof that a worker ran.

| Field | Purpose |
|---|---|
| `task`, `variant`, `pair`, `position` | Frozen task ID, variant, pair number, and 1/2 position in the pair |
| `host`, `active_model`, `effort`, `permissions` | Equal controls for both variants in a pair |
| `command`, `task_prompt_sha256`, `request_sha256` | Actual command and hashes of the verbatim task and the actual request, encoded as UTF-8 |
| `fixture_sha256`, `grader_before_sha256`, `grader_after_sha256` | The actual fresh fixture copy and the grader inputs before and after the run, compared against the frozen checkout |
| `routing_decision` | `route`, `worker_selected`, `worker_model`, `effort`, `fallback_reason` |
| `actual_dispatch` | `worker_ran`, actual `worker_model` and `effort`, and `status` (`ok`, `failed`, `cancelled`, `denied`, `not_dispatched`, or `unknown`) |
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
dispatch. If a selected worker's dispatch is unconfirmed, use `status: "unknown"` and
`worker_ran: null`. Leave its actual model, effort, usage, and total cost null, and record
why the run failed. Do not retry or count that worker as a confirmed no-op.

## Collecting and checking results

1. Use a clean checkout of one fixed commit. Run the preview steps above and save the schedule
   and expected fingerprints. Immediately before each run, fingerprint the actual fresh copy
   before installing the skill or adding host files. For example:

   ```bash
   python benchmarks/paired_benchmark.py --fingerprint T03 --fixture-copy <fresh-fixture-copy>
   ```

   Copy the observed `fixture_sha256` and `grader_sha256` into `fixture_sha256` and
   `grader_before_sha256` in the record. Run `--fingerprint T03` again after the run and grade
   to record `grader_after_sha256`. The grader digest covers the task check and shared
   report helper, plus the hidden suite where used. Keep the grading checkout immutable and outside the
   edited workspace. Hashes detect differences; they do not enforce permissions or prove
   what a model ran.
2. With spend approval, use the same qualified host integration for every pair. Record the
   command, controls, host dispatch and action evidence, both roles' usage including cache,
   failures, latency, total cost, and check result for each run. Graders run submitted Python
   for T04 and T09. Do not run them on worker output outside a qualified, network-disabled
   sandbox that also contains the test process and its children. The intended grader arguments
   are `<check-script> <run-directory> benchmarks/fixtures/inventory`. Use native host
   evidence, not a model's self-report. Keep raw logs local and redact sensitive arguments.
3. Validate and summarize from the original frozen checkout; this makes no model calls:

   ```bash
   python benchmarks/paired_benchmark.py --records results.jsonl
   ```

   Validation checks the frozen prompts, task IDs and fingerprints, alternating pair order,
   equal controls, and consistency of run outcomes. Exit 1 means invalid records; exit 2 means the file or
   arguments could not be read; exit 3 means incomplete coverage, unknown costs, or a deviation
   from the expected dispatch pattern. Exit 0 validates the records, not the release. Add
   `--gate` to screen the exact schedule against one recorded rate snapshot: exit 3 is
   inconclusive, and exit 4 fails the cost or automated quality threshold. A passing screen
   still requires independent source and critical-regression review.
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

## Repeated requests (separate, not yet qualified)

Start each arm with the frozen T09 request. In the same master thread, after grading the
first request, send this follow-up in both arms (add the activation prefix only in the
Tierly arm):

> Add `Store.reserved_quantity(sku, now) -> int`. Return the sum of unexpired reservations
> for that SKU and raise `ValueError` for an unknown or removed SKU. Use only the supplied
> time. Extend the reservation tests and design note without changing existing behavior.

Freeze a separate follow-up grader before collecting runs. It must cover the first request's
invariants, per-SKU counts, expiry at the boundary, release, and unknown or removed SKUs.
Both arms start from fresh copies and use identical per-request file and check grants. Do not
copy an output from one arm to the other. The worker receives only selected task inputs,
not the master's thread; even in a repeated session, each Tierly request authorizes at most
one worker.

Verify the held master thread and both turn IDs. Use differences between confirmed
cumulative usage snapshots for that thread, including cache counts, rather than summing
cumulative totals. Missing final snapshots or inconsistent counts stay unknown. Retain failed
first requests and any incurred usage; a follow-up that could not run is incomplete, not a
zero-cost success. Report per-request quality and the combined two-request cost separately
from the frozen single-request study. The current runner opens a fresh thread per case and
must not be used as evidence of same-session savings.
