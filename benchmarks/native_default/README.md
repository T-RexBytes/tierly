# Does Tierly improve stock native delegation?

This study is separate from the [frozen active-model-only control](../PAIRED.md). That older
experiment asks whether the scoped bridge beats a solo active model. This one asks whether
Tierly adds anything when the plain harness already has native agents and can use them as
it normally would. Neither an offline replay nor one live calibration can answer the latter.

## Three arms

| Arm | Request and environment |
| --- | --- |
| `stock_natural` (primary control) | Exact base task, native agents available; no Tierly skill or delegation hint. The harness may decline to delegate. |
| `stock_explicit` | Same base task with a neutral suggestion to delegate if useful and review the result. Native agents remain available; no Tierly skill. |
| `tierly` | Same base task with the `Use Tierly: ` prefix and matching Tierly skill installed. Same native agents and permissions as stock. |

Give each arm the same harness version, active model and effort, available worker catalog,
capacities, initial context, budget, sandbox, and tools. Do not force dispatch, worker model,
retry, check, or a specified degree of delegation in only one arm. Tierly's native capability
and allowed fallback still matter: if the harness cannot support the requested Tierly workflow,
keep the unavailable outcome. Do not bolt on the scoped bridge for only one arm or weaken
constraints to get a worker. Use fresh disposable sessions, the actual same frozen task/fixture
and grader, and blind the review to arm when possible. Record the effective settings, not
just a CLI feature flag. The study compares these workflows on one qualified host, not all hosts.

## Run the offline checks

```sh
python benchmarks/native_default/compare.py plan
python benchmarks/native_default/compare.py report --synthetic
python benchmarks/native_default/compare.py --task T03 --blocks 1 plan
```

The default plan covers T04 (tiny rename), T03 (architecture documentation), and T09 (larger
implementation + tests). One block is one run per arm; six blocks cycle through every arm order,
including each arm in every position twice. The researcher must define the block count, model
budget and quality gates before collection. Save the printed plan, the tested skill revision,
and the controls in a local study note. The command performs no model calls, does not run the
checkers, and does not touch user config. The synthetic ledger demonstrates that stock can
legitimately delegate, Tierly can also delegate, and failed workers with missing usage must make
costs unknown. Synthetic statistics demonstrate the reporting path only.

### Codex no-model preflight

```powershell
python benchmarks/native_default/codex_probe.py
```

On Windows with Codex CLI 0.180.0, this starts three fresh app-server sessions in disposable
homes. It checks the effective native-agent feature flags without changing them, confirms
Tierly is discovered only in its assigned arm, verifies the same active model settings,
and checks that the T03 fixture is unchanged. It opens ephemeral threads but sends no
`turn/start` requests. By default it uses empty profiles and does not consume your existing
Codex configuration, instructions, or credentials. Its `live_ready` remains false: a feature
flag and a started thread do not prove worker dispatch, exact permissions, or cost accounting.

Use `--study-home <dedicated-profile>` to inspect a dedicated profile that you have separately
signed in to with the normal Codex login flow. That opt-in lets Codex use its local state in the
named profile; the probe checks account type without refreshing its token. It rejects the
personal Codex home, profiles inside the checkout, and profiles with configured MCP servers
or unrelated instructions. Do not copy personal credentials to set up a profile.

A dedicated signed-in benchmark profile, child-safe native edit/grade permissions in every
arm, and independently qualified child usage accounting are still prerequisites to a live
calibration.

## Collect actual evidence (not automated by this preview)

1. Obtain approval for the live-run budget. Start with one **T03 calibration block**. In each
   fresh disposable session, prove native agent availability, keep the controls identical across
   arms and use the exact printed request. Verify the actual workspace and grader fingerprints
   against the plan before dispatch, then recheck the trusted grader after execution. End
   calibration if child usage or permission evidence is unavailable. Retain failures and
   observations in order—do not retry or replace runs.
2. From native events, record each actual root and descendant turn exactly once (including failed
   or cancelled turns). Use local opaque IDs to link parent and child; do not publish history or
   confidential paths. Do not record an event for an agent that was merely selected. Mark worker
   visibility `unknown` when the event stream cannot rule out omitted workers. Set accounting
   `exclusive` only if each usage row covers its own turn and no descendants; do not mix an
   inclusive parent total with separate child usage. Missing values are `null`. For a local
   Codex app-server notification capture, `python benchmarks/native_default/codex_events.py capture.jsonl --root-thread <id>`
   extracts candidate turns. It matches native spawn and child metadata, uses the last observed
   cumulative counters only for a fresh single-turn thread, and replaces native IDs with local
   aliases. It never certifies visibility or exclusivity; both remain `unknown` until separately
   qualified. Keep the raw capture local. The report does not include prompts or command output.
3. Use the same independent checker for all arms. The reviewer also records critical regressions
   and rates the handoff separately: `0` absent, `1` states a disposition, `2` also names what was
   independently verified, `3` also separates the remaining uncertainties and next action. Use
   `null` when the check or review was not performed. A check pass with a critical regression or
   unknown regression verdict is not a successful run in this report. Never execute a candidate's
   code outside the approved sandbox.

### JSONL record contract

One object per run in the order printed by `plan`, using the same `--task`/`--blocks` arguments
for the report. The following is a **shape example**, not run evidence. Replace the sample
one-letter identifiers and hashes with your observed controls and printed fingerprints.

```json
{
  "schema": "tierly.native-default/v1",
  "source": "native",
  "task": "T03", "block": 1, "position": 1, "arm": "stock_natural",
  "base_sha256": "<from plan>", "request_sha256": "<from plan>",
  "fixture_sha256": "<from observed input>", "grader_sha256": "<from observed grader before run>",
  "grader_after_sha256": "<from observed grader after run>",
  "controls": {
    "host": "Codex", "host_version": "<version>", "active_model": "<exact ID>", "active_effort": "low",
    "effective_settings_sha256": "<digest of the matched controls>", "native_delegation": true
  },
  "worker_visibility": "complete", "accounting": "exclusive", "run_status": "completed",
  "turns": [{"id": "a", "parent": null, "model": "<exact ID>", "effort": "low", "status": "completed",
    "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_tokens": 10, "cache_write_tokens": 0}}],
  "quality": {"check_passed": true, "critical_regression": false, "handoff_score": 2},
  "wall_seconds": 3
}
```

Include the normalized effective tool, permission, context, catalog, resource-limit and feature
settings in the private controls digest, excluding the assigned arm's prompt and skill attachment.
Each turn's `parent` is `null` for the root or its observed parent's ID for a descendant. Record
observed effort (`null` if a descendant's effort is unobservable); the root's model and effort must
match the declared controls. The input count includes cached input; output includes reasoning
when the provider counts it there. Do not
add a separate reasoning field to an inclusive output value. For a confirmed pre-dispatch stop,
use `run_status: not_started` with an empty turn list. If even root dispatch is not observable,
use `unknown` for both run status and worker visibility and leave turns empty. Retain known
worker turns even when visibility is incomplete. Optional complete wall time is in seconds.

```sh
python benchmarks/native_default/compare.py --task T03 --blocks 1 report --records results.jsonl
```

To calculate API-equivalent estimates, pass `--rates rates.json` with that same command. Use the
[dated short-context snapshot format](../PAIRED.md#experimental-matched-windows-runner) from the
older study: `basis: standard-short-api-equivalent`, ISO `date`, HTTPS `source`, a
`short_context_limit`, and `models` keyed by exact ID with positive `input`, `cached_input` and
`output` USD per million. An unknown model/rate, ambiguous context tier, cache-write pricing or
incomplete actor accounting leaves that run unpriced. These estimates are **not** subscription charges.

## Interpret the result

The report shows pass counts, native dispatch visibility, handoff quality, latency and usage by
assigned arm, including failures. It does not drop no-worker or unsuccessful runs. Partial plans
exit 3; contradictory evidence exits 2. A complete arm only gets a mean when every assigned run
has that metric. A cost per passing task includes costs from that arm's failures. Native records are labeled `operator_normalized_unverified`:
a completed ledger is not authenticated native evidence, and the report never certifies a savings claim.
Pre-register a meaningful quality and cost threshold and run enough complete matched blocks.
Publish the exact host, scope, evidence coverage, failures and uncertainty before discussing
benefit. Replicate on an independent harness and fresh tasks before making broader claims.
