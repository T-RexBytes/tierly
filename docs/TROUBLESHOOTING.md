# Troubleshooting

These notes describe the behaviour of the former Tierly plugin, recorded while it ran. They are
kept because that behaviour is what the pilot measured, not because anything here can be run from
this repo. Tierly is not installable; the prototypes live in
[examples/orchestration/](../examples/orchestration/README.md) and take effect only if you
reconstruct a plugin by hand from them.

## The prototypes do not show up as a command

They cannot. The plugin manifests were removed in 2026-12, so a Claude Code session loads nothing
from this repo. See [examples/orchestration/README.md](../examples/orchestration/README.md) for
what a manual reconstruction would involve.

## Claude never used Tierly unless invoked

That was intended (guarantee N1). Tierly's skill had `disable-model-invocation: true`, so Claude
could not load it on its own.

## Every subagent seemed to run on the same model

Check whether `CLAUDE_CODE_SUBAGENT_MODEL` and `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` were set in the
environment or settings. With the force variable on, Claude Code ignores agent `model` fields, so
routing cannot take effect. Tierly never changed these; they have to be unset by hand.

## The report said "reduced verification"

The account could not run Sonnet for the watcher, so the watcher role fell back to architect in a
review-only brief. Results were still reviewed, but the report said "reduced verification".

## Approval was asked in plain text instead of a question card

AskUserQuestion was not available in the session. Replying "approve" or describing edits worked.
Running `--plan-only` first and then `--yes` kept the approval inside one turn.

## A task stopped with "blocked"

The agent needed something its brief did not give it (a decision, a file, a permission). The
report listed what. The fix was to answer it, then rerun the remaining work.

## A permission prompt appeared during a run

Tierly worked under the session's normal permission rules and never bypassed them. A denied
action marked that task as blocked; Tierly did not try another way around it.

## Costs looked higher than expected

This matches the measured pilot: current Tierly cost about 1.6 times plain Opus on two tasks. See
[docs/BENCHMARK-RESULTS.md](BENCHMARK-RESULTS.md).

- Very small tasks should have taken the direct path. If they did not, that was a bug.
- `--profile quality` reviewed every write task and routed higher; `balanced` or `budget` cost
  less.
- The cost index was an estimate. Actual spend came from the Claude usage view.
