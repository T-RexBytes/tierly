# Tierly

<p align="center"><img src="docs/assets/tierly-logo.png" alt="Tierly" width="420"></p>

**Research snapshot.** Tierly is not installable. It is not a Claude Code plugin or skill, and
there is no marketplace manifest. The manifests were removed in 2026-12 and the repo now keeps
the prompt prototypes, the benchmark harness and the recorded results of an experiment.
Tierly is a Claude Code plugin that plans larger tasks, routes work to suitable Claude tiers,
checks non-trivial changes with a watcher, and reports what ran. It runs only when you invoke it.

[![CI](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml/badge.svg)](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml)

## The measured result

In a two-task pilot, Tierly cost **$0.60** against **$0.37** for plain Opus, about **1.6 times
more**, with the same pass rate (2 of 2 tasks). One run per task; this is a pilot, not a
statistically solid result.

The cheap tiers' own work was a small part of the cost. Most of it was orchestration overhead on
Opus. Savings were expected only where delegated work is large compared with planning, and that
case was not measured. Method, per-task numbers and limits:
[docs/BENCHMARK-RESULTS.md](docs/BENCHMARK-RESULTS.md).

## What the experiment was

The idea: run one plan-first orchestrator that splits a task into micro-tasks, scores how much
attention each one needs, and routes each to the cheapest Claude tier that can do it well. A
read-only watcher then checks every non-trivial change, and failed work is redone one tier up.

The prototypes assumed Claude Code subagents with per-agent `model` and `effort`, dispatched by
a skill that ran only when invoked. Agents were plain Markdown with frontmatter; the routing
table lived in one JSON file that the validator checked against the agent files.

### Tiers used in the prototypes

| Tier | Model / effort | Typical work |
|---|---|---|
| scout | Haiku / low | Read-only lookups |
| worker | Haiku / medium | Mechanical edits from a clear specification |
| builder | Sonnet / medium | Well-specified features and bug fixes |
| builder-plus | Sonnet / high | Harder implementation and debugging |
| architect | Opus / high | Design and judgment-heavy work |
| watcher | Sonnet / high | Independent read-only review |

## Repository layout

| Path | What |
|---|---|
| `docs/BENCHMARK-RESULTS.md` | The pilot: numbers, method, how to read them |
| `docs/BUILD-SPEC.md` | Historical design of the former plugin |
| `docs/SAVINGS-MODEL.md` | Where savings were expected, and why they did not show up here |
| `examples/orchestration/` | Prompt prototypes: orchestrator, six agents, reference files, evals |
| `benchmarks/` | Harness, tasks, fixtures and check scripts |
| `scripts/validate_repo.py` | Static checks over the prototypes and the routing table |
| `tests/` | pytest suite for the validator and the benchmark harness |

`scripts/` and the tests still run on the snapshot, and the benchmark harness still runs its
baseline variant. The Tierly benchmark variant does not: it was built around the former plugin and
now needs a Claude plugin reconstructed by hand from `examples/orchestration/` in a separate
directory. Plugin manifests must not come back here. See
[benchmarks/README.md](benchmarks/README.md).

## Running the checks locally

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
```

## History

Tierly was built in 2026-11 as a Claude Code plugin and reached a working pilot but never a
release. It was frozen as this snapshot in 2026-12: the plugin manifests were deleted, and
`plugins/tierly/` became `examples/orchestration/`. The build spec, the guarantees and the MVP
scope are kept as design records. See [CHANGELOG.md](CHANGELOG.md) and
[docs/MVP.md](docs/MVP.md).

## License

MIT. Copyright Sourish Panda. See [LICENSE](LICENSE).
