# CLAUDE.md

Instructions for Claude Code (and humans) working **on** this repository.

## What this repo is

Tierly is a research snapshot, not an installable Claude Code plugin or skill. It records an
experiment: planning a task, routing each micro-task to the cheapest Claude tier that can do it
well (Haiku, Sonnet, Opus at set effort levels), checking the work with a read-only watcher, and
reporting. The prompt prototypes live under `examples/orchestration/` as plain files with no
loadable frontmatter and no plugin manifest. The measured pilot found Tierly cost more than plain
Opus on the tested tasks; see `docs/BENCHMARK-RESULTS.md`. The historical design is
`docs/BUILD-SPEC.md`; the former MVP scope is `docs/MVP.md`.

## Layout

| Path | What |
|---|---|
| `examples/orchestration/skills/tierly/orchestrator.md` | The orchestrator prompt prototype (keep under 500 lines) |
| `examples/orchestration/skills/tierly/reference/tiers.json` | **Single source of truth** for tiers, models, effort, bands |
| `examples/orchestration/skills/tierly/reference/*.md` | Rubric, templates, watcher rubric |
| `examples/orchestration/agents/*.md` | The six agent prompt prototypes |
| `examples/orchestration/evals/` | Behavioral eval cases for the former plugin setup |
| `scripts/validate_repo.py` | Static checks run in CI |
| `tests/` | pytest suite |
| `benchmarks/` | Cost and quality harness, tasks, fixtures |

## Commands

```bash
python -m pip install -r requirements-dev.txt   # once
python scripts/validate_repo.py                 # must pass before every commit
python -m pytest -q                             # must pass before every commit
python benchmarks/run_benchmark.py --dry-run    # show benchmark commands without running them
```

The benchmark Tierly variant is historical/manual: it needs a Claude plugin reconstructed
outside this repo from `examples/orchestration/`. This repo ships no plugin manifest and no
install instructions.

## Invariants (never break these)

1. **Not installable.** No `.claude-plugin/marketplace.json`, no `plugin.json`, no `SKILL.md`,
   and no loadable skill/agent frontmatter anywhere in the repo. The validator enforces this.
2. **No probing in the prototypes.** Neither the orchestrator prompt nor any agent prompt may
   tell Claude to run web, network or shell actions for Tierly's own purposes. Such actions
   happen only when the user's task needs them and the plan lists them.
3. **`tiers.json` is authoritative.** The orchestrator routing card must match `tiers.json`, and
   the validator checks it together with the agent header bullets. Changing a tier's model or
   effort means changing `tiers.json`, the matching agent header, `ROUTING.md`,
   `BUILD-SPEC.md` section 5.4, and the README table in the same PR.
4. **Honest cost claims.** Anything shown as a cost figure is either labeled an estimate or comes
   from the benchmark suite. The pilot's negative result stays in the README until repeated
   benchmarks supersede it.
5. **Agents never spawn agents.** `Agent` stays in every agent's disallowed-tools header bullet.
6. **No hooks or settings tricks in prototypes.** The prompts must not instruct Claude to add
   hooks, edit settings, change permissions, or suppress the user's own tools.

## Style

- Plain, direct English. Short sentences. No marketing language in docs or prompts.
- Prompts give reasons for rules; they read as instructions to a capable colleague, not shouted
  commands.
- Markdown: one H1 per file, tables for comparisons, fenced code blocks with a language.
- Python: standard library plus PyYAML only for `scripts/`; type hints; no network access.

## When changing routing

Routing changes need evidence. Run the benchmark suite before and after, and put both result
tables in the PR. Quality (pass rate) must not drop. See `CONTRIBUTING.md`.

## When Anthropic ships a new model or changes effort guidance

Open a "routing review" issue. Re-read the effort documentation, update `tiers.json`, the agent
headers and `docs/PRICING-SNAPSHOT.md` (with the new date), re-run benchmarks, then update the
snapshot notes.
