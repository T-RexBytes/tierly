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

For a preview, test from a clean export of the candidate and replay the Windows example's
preflight with native MXC. Redact logs and distinguish a no-model check from a live run.
After approval, tag the verified commit on `main`. Build the skill-only asset from that tag:

```bash
git archive --format=zip --output=tierly-skill.zip v0.1.0-alpha.1 LICENSE skills/tierly
```

Unpack the asset and verify the three skill files and license before publishing it. The
GitHub source archive contains the optional Windows host. Do not imply a savings result
or advertise support for unverified hosts.

Keep local plans, old prototypes, retired benchmark material, credentials, and run logs out
of the shared checkout. Report security issues via [SECURITY.md](SECURITY.md). Follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
