# Orchestration prototypes (historical)

These are the prompt prototypes from the former Tierly Claude Code plugin. They are kept as
reference for the design described in [BUILD-SPEC.md](../../docs/BUILD-SPEC.md). Nothing here is
loaded by anything: the plugin manifests are gone, so this directory has no effect on a Claude
Code session.

The idea behind them: one orchestrator splits a task into micro-tasks, scores how much attention
each needs, routes each to the cheapest Claude tier that can do it well (Haiku for lookups and
mechanical edits, Sonnet for implementation, Opus for design), and a read-only Sonnet watcher
reviews every non-trivial change. Failed work is redone one tier up.

| Path | What |
|---|---|
| `orchestrator.md` | The procedure. This was `SKILL.md`; its frontmatter was stripped when the plugin was removed |
| `agents/*.md` | scout, worker, builder, builder-plus, architect, watcher |
| `skills/tierly/reference/` | Routing table `tiers.json`, rubric `ROUTING.md`, and the plan, brief, report and watcher templates |
| `evals/` | Behavioral eval cases E1–E6, E9 and E10, with graders |

## Reconstructing a run

To reproduce the recorded behavior you have to rebuild a plugin by hand from these files, in a
separate directory outside this repo, and give it the frontmatter the build spec lists (section
5.2 for the orchestrator, section 5.3 for the agents). That is a manual reconstruction, not a
supported install path. Manifests must not be added back to this repo; the validator and the CI
sweep reject them. The recorded results are in
[docs/BENCHMARK-RESULTS.md](../../docs/BENCHMARK-RESULTS.md).
