# Contributing to Tierly

Keep the installable skill in [`skills/tierly/`](skills/tierly/). It must be opt-in and use
native host capabilities. Keep the routing helper on the Python standard library. See
[AGENTS.md](AGENTS.md) for the working rules.

## Verify changes offline

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```

Add regression tests for changed behavior and update the skill reference when the config or
worker contract changes. Keep the frozen benchmark fixtures intact when collecting results.
No benchmark should call a model in CI. Follow the [paired benchmark gates](benchmarks/PAIRED.md#gate-and-limits)
for quality or savings claims. Report only host and OS combinations you actually verified.

Keep local plans, old prototypes, retired benchmark material, credentials, and run logs out
of the shared checkout. Report security issues via [SECURITY.md](SECURITY.md). Follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
