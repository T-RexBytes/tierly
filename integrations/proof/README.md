# Tierly Proof preview

**Give a second model one bounded task. Keep your primary model in charge. See what ran.**

Tierly Proof is an optional companion in the full source archive, not a change to the portable
skill. It demonstrates and validates proposal outcomes without exposing prompts, proposals,
file paths, model IDs, account data, or hashes of private content. The skill ZIP still contains
only the skill and license. Nothing starts when the skill is installed or on an ordinary prompt.

## Try the 60-second demo offline

From the source repository with Python 3.10 or newer:

```sh
python integrations/proof/cli.py demo
python integrations/proof/cli.py demo --json | python integrations/proof/cli.py verify -
```

A synthetic parser drops empty CSV fields. The real Tierly router selects a worker from a
frozen catalog, the demo replays a proposed test, and a deterministic review checks whether
it would catch the bug. Neither a model nor the proposed code runs. The receipt always
identifies this as `replay`, with `dispatch: not_live`.

Try the alternatives:

| Command suffix | Result |
| --- | --- |
| `demo --case rejected` | The proposed test accepts the bug. Review rejects it (exit 3). |
| `demo --case unavailable` | Routing finds no usable model. No proposal (exit 3). |
| `demo --case contradictory` | The fixture claims a worker used a tool. No receipt is emitted (exit 2). |
| `verify receipt.json` | Exit 0 means the shape and evidence fields are consistent, even for a failed run. It does not mean the run succeeded. |

The [versioned receipt schema](receipt-v1.schema.json) describes the JSON shape. The verifier
also checks cross-field rules and derives the outcome; it rejects additional fields and duplicate
keys. For example, an unknown dispatch cannot carry a live proposal. Receipts are **not
signed or authenticated**, cannot bind back to a specific file or proposal, and do not prove
semantic correctness. An untrusted producer can fabricate a consistent receipt. Do not use one
in place of native evidence, review, or a benchmark result.

## Try a native proposal on Windows

This is a separate opt-in preview using the existing native Codex app server. It was smoke-tested
on Windows with Codex CLI `0.180.0`, one disposable UTF-8 source file and a single `low` effort
worker turn. It does not establish support in ordinary Codex chat, other hosts, or other OSes.
No file permissions are granted to worker tools because there are no worker tools. The worker's
ephemeral thread starts in empty scratch with no attached environment and receives only the
explicit task and named source bytes. It cannot edit the project or run its tests. The CLI never
changes host settings or uses API-key fallback.

1. Use a disposable project with the matching portable skill installed under `.agents/skills/tierly/`.
   Copy one non-sensitive UTF-8 source file into that project (at most 8,000 bytes).
2. From the Tierly source checkout, run the following in PowerShell. The active model or human
   invoking it is responsible for scoping the task and reviewing the result. Use real IDs from
   your ChatGPT subscription: the CLI checks the worker against the catalog, honors the supplied
   active model's existing Tierly pins, and confirms the selected worker model and effort before dispatch.

   ```powershell
   $project = 'C:\path\to\your\disposable-project'
   $active = Read-Host 'Current planning/review model ID'
   $worker = Read-Host 'Distinct worker model ID'
   python integrations/windows/proposal.py --subscription --workspace $project `
     --input parser.py --active $active --worker $worker --effort low `
     'Use Tierly: Propose a regression test for the parser dropping empty fields. Do not edit or run it.'
   ```

3. Inspect the returned `proposal` yourself. `proposal_ready` means the native isolated turn
   completed with a proposal, not that the proposal passed review. The output envelope can
   contain sensitive text; **share only the `receipt` object**, and only if you choose. The
   receipt's native review state remains `not_performed`; it never claims the active model
   reviewed anything. The CLI never applies proposals or substitutes another worker or workflow.

`--receipt-only` emits just the receipt for a run whose proposal you do not need to see. It still
starts the authorized worker turn; do not rerun a task just to obtain a shareable receipt.
Unverified dispatch remains `unknown`; a deadline does not prove a remote turn stopped. The
adapter requests native interruption and closes its app-server process. This path requires an
existing ChatGPT subscription with headroom and never makes an automatic retry.

## Language and performance

Keep Python for the portable router, receipt validator, replay, and orchestration. They use
only the standard library, and the Windows permission boundary remains native regardless of
language. TypeScript is worth considering for a host that already ships Node; Go is a candidate
if installing Python becomes a measured distribution obstacle; Rust is a candidate for a
small native process supervisor if containment or shutdown tests expose a concrete need.
Do not migrate the skill or duplicate routing logic for any of these pilots.

```sh
python integrations/proof/perf.py --runs 25
```

The profiler separates Python process startup, new-process verification, new-process replay,
and in-process receipt validation. It launches no host or model, imposes no timing gate in CI,
and measures fresh processes on the current machine, not cold OS caches. Before changing
languages, also measure native handshake, time to first response, and cancellation to cleanup
separately on supported hosts. Consider a pilot when local overhead exceeds both 250 ms p95
and 10% of measured end-to-end latency, or when there is a reproducible containment gap.
Require behavioral parity and no orphaned processes before adopting it. These are decision
criteria, not benchmark results or cost claims.
