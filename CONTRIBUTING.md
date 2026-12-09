# Contributing to Tierly

Thanks for helping. Tierly is a research snapshot: the prompts, the benchmark harness and the
recorded results of an experiment that was never released. The bar for changes is evidence, not
opinion. Please read this page before opening a pull request.

## Ground rules

- Read [docs/BUILD-SPEC.md](docs/BUILD-SPEC.md) and [CLAUDE.md](CLAUDE.md). The invariants in
  CLAUDE.md are not negotiable in a PR; changing one needs an issue and maintainer agreement first.
- One logical change per PR. Small PRs get reviewed faster.
- Be kind. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Keep the snapshot honest. Do not add install instructions, plugin manifests or release
  language. The manifests were removed in 2026-12; see [docs/BUILD-SPEC.md](docs/BUILD-SPEC.md).

## Development setup

```bash
git clone https://github.com/T-RexBytes/tierly.git
cd tierly
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
```

The prototypes under `examples/orchestration/` are Markdown only; nothing in the repo loads them.
See [its README](examples/orchestration/README.md) if you want to rebuild a local plugin to rerun
an experiment. That is a manual reconstruction, not a supported path.

Manual checks written for the former plugin are in [docs/MANUAL-CHECKS.md](docs/MANUAL-CHECKS.md).

## Kinds of change

| Change | What the PR needs |
|---|---|
| Docs, typos, templates wording | CI green |
| Validator or tests | CI green; a test for each new rule |
| Prompt changes (orchestrator.md, agents, reference files) | CI green; any behavioral eval you could reproduce, with the result in the PR |
| Routing (tiers, models, effort, bands, floors, watcher policy) | Everything above, plus benchmark evidence (see below) |
| Anything else (new tool, script, dependency) | An issue agreed first; spec update in the same PR |

The routing card in `orchestrator.md` must match `tiers.json`, and the validator checks it.

## Routing changes need benchmark evidence

1. Run the suite on `main`: `python benchmarks/run_benchmark.py --out before.jsonl`
2. Apply your change and run it again: `--out after.jsonl`
3. Paste both summary tables in the PR.

A routing change is accepted only if the pass rate does not drop and total cost does not rise.
Running benchmarks needs an Anthropic API key and costs money. The Tierly variant now needs a
plugin rebuilt by hand from `examples/orchestration/` in a separate directory, so in practice a
change is judged on the baseline rows and on reasoning about the routing table.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`,
`test:`, `ci:`, `refactor:`, `chore:`. Routing changes use `feat(routing):` or `fix(routing):`.

## Pull request checklist

The PR template repeats this list.

- [ ] `python scripts/validate_repo.py` passes
- [ ] `python -m pytest -q` passes
- [ ] Docs updated (spec, README, and a dated entry in CHANGELOG.md)
- [ ] Eval or benchmark evidence attached where it applies
- [ ] No hooks, settings, MCP/LSP servers, monitors or executables added to the repo or the
      prototypes
- [ ] No install instructions or plugin manifests reintroduced

## Snapshot maintenance

There is no release process. The plugin was never released, no version tags exist, and the plugin
manifests were deleted in 2026-12. Maintenance means keeping the validator and tests green, the
links and spelling clean, and the docs accurate about what was and was not measured.

If someone asks for the former plugin behavior, point them at
[docs/BUILD-SPEC.md](docs/BUILD-SPEC.md) for the design and
[docs/BENCHMARK-RESULTS.md](docs/BENCHMARK-RESULTS.md) for what the pilot found. Do not describe
this repository as installable.

## Reporting bugs and proposing features

Use the issue templates. Security problems go to [SECURITY.md](SECURITY.md), not public issues.
