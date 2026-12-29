# Tierly contributor instructions

`skills/tierly/` is the installable, harness-agnostic skill. Start with [README.md](README.md)
and [CONTRIBUTING.md](CONTRIBUTING.md).

- Tierly runs only when the user asks. The preview's worker proposes changes; the active model
  applies edits and checks them. The target is scoped worker edits and tests while the master
  plans and reviews. If a host cannot supply a capability, say so and do not fake delegation.
- Reuse native host tools. No extra skill runtime dependencies, permission changes, or
  disclosure of credentials or unrelated workspace data.
- Put product tests under `tests/`. Keep the CI and tests offline. Use the
  [paired benchmark](benchmarks/PAIRED.md) for savings; ask before paid runs or publishing.
- Windows first, then Linux, then macOS. If local notes are present, resume at
  `docs/NEXT-SESSION.md`. Do not depend on local-only files in public code, CI, or Markdown links.

```bash
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```
