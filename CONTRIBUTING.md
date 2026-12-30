# Contributing to Tierly

Bug reports, documentation, regression tests, and host compatibility reports are welcome.
Use [GitHub Issues](https://github.com/T-RexBytes/tierly/issues) for public discussion. For
vulnerabilities, follow the [security policy](SECURITY.md) instead. All contributors are
expected to follow the [code of conduct](CODE_OF_CONDUCT.md).

## Find the right place to change

- [`skills/tierly/`](skills/tierly/) is the portable installable skill. Keep the package
  harness-agnostic, opt-in, and free of new runtime dependencies.
- [`integrations/windows/`](integrations/windows/) is the separate, optional Windows host.
  A host-specific capability never becomes a requirement for the portable skill.
- [`tests/`](tests/) holds product regressions. Keep tests and CI free of live model calls.
- [`benchmarks/PAIRED.md`](benchmarks/PAIRED.md) defines the comparison procedure. Do not
  change frozen tasks or fixtures while collecting evidence.

See [AGENTS.md](AGENTS.md) for the behavioral contract. Changes to routing or execution
should include a regression test and update the relevant skill documentation.

## Test locally

Run from the repository root with Python 3.10 or newer. CI currently uses Python 3.12.

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```

For host changes, use a disposable workspace and report the host version, OS, and observed
result. Keep a dry run, no-model preflight, live run, and paid benchmark clearly separate.
Do not attach private logs, credentials, working directories, or provider account details.

## Submit a pull request

1. Fork or branch from `main`. Keep a pull request focused on one change.
2. Explain what changed, why it matters, and which checks you ran. For documentation-only
   changes, check that examples and links still work.
3. Open the pull request against `main`. GitHub requires the branch to be up to date, the
   Windows and Ubuntu CI checks to pass, and review conversations to be resolved. These
   rules apply to maintainers too.

## Release checklist

Maintainers verify the candidate from a clean export and test the Windows example's native
preflight when the optional host changes. Check discovery separately from model dispatch;
report the exact harness version and level verified. After approval, tag the verified `main` commit
and build the skill-only archive from that tag. For example:

```bash
git archive --format=zip --output=tierly-skill.zip HEAD LICENSE skills/tierly
python scripts/validate_repo.py --skill-archive tierly-skill.zip
```

Run these commands at the exact release commit. Attach the verified ZIP and its SHA-256 checksum.
The GitHub source archive contains the optional Windows host. State the verified scope and
mark previews as pre-releases. Do not claim savings without the paired benchmark or schedule
paid runs or publish releases without approval.

The README uses `assets/tierly-logo.png`. To update the repository's link preview, upload
[`assets/tierly-social-preview.png`](assets/tierly-social-preview.png) under GitHub
**Settings → General → Social preview**. Committing the image does not change that setting.
