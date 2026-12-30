# Contributing to Tierly

Documentation, fixes, regression tests, and harness compatibility reports are welcome. Use [GitHub Issues](https://github.com/T-RexBytes/tierly/issues) for public reports and proposals. Report vulnerabilities privately under the [Security policy](SECURITY.md). The [Code of Conduct](CODE_OF_CONDUCT.md) applies to all contributions.

## Project boundaries

| Path | Responsibility |
| --- | --- |
| [`skills/tierly/`](skills/tierly/) | Portable Agent Skill, routing reference, and read-only selection helper. Keep it opt-in and free of new runtime dependencies. |
| [`integrations/windows/`](integrations/windows/) | Optional installer, native proposal adapter, and scoped Windows bridge. Do not make them prerequisites for the portable skill. |
| [`integrations/proof/`](integrations/proof/) | Optional offline demo, content-free receipt contract and local profiling. Receipts never authenticate a producer or replace native evidence. |
| [`tests/`](tests/) | Product regressions. Keep CI and the test suite free of live model calls. |
| [`benchmarks/`](benchmarks/) | Matched cost and quality comparisons. Follow the [paired benchmark procedure](benchmarks/PAIRED.md) and do not change frozen inputs mid-study. |

Read [AGENTS.md](AGENTS.md) before editing. Normal requests must remain unchanged. Do not replace native permission enforcement with prompts or weaken the worker scope for compatibility.

## Develop and test

Run from the repository root with Python 3.10 or newer. CI uses Python 3.12.

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```

Use a disposable workspace for host tests. In compatibility reports, include the Tierly revision, Windows and harness versions, and what you verified: discovery, no-model preflight, proposal dispatch, or scoped edit and check. These results are not interchangeable. Do not attach credentials, private logs, provider account details, or workspace contents.

## Submit a pull request

1. Branch from `main`. Keep the change focused and explain what problem it solves.
2. Add a regression test for behavior changes. Update the relevant guide when installation, routing, or permissions change. For documentation, check links and examples.
3. Include the checks you ran and any limits you did not test. Open the PR against `main`.
4. Keep the branch current, wait for the required Windows and Ubuntu checks to pass, and resolve review conversations before merging.

## Release checklist

Maintainers verify a clean export and run the native Windows example's no-model preflight when the optional bridge changes. Publish only after approval and passing CI on `main`. From the exact approved commit, build and verify the skill ZIP:

```bash
git archive --format=zip --output=tierly-skill.zip HEAD LICENSE skills/tierly
python scripts/validate_repo.py --skill-archive tierly-skill.zip
```

Tag that commit and attach the verified ZIP and SHA-256 checksum. The GitHub source archive contains the installer and optional Windows bridge. Mark previews as prereleases and document only the scope verified. Ask before paid runs; do not claim savings without the matched benchmark evidence.

To update the repository's link preview, upload [`assets/tierly-social-preview.png`](assets/tierly-social-preview.png) under GitHub **Settings → General → Social preview**. The image in the README is separate from that setting.
