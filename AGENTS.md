# Tierly contributor instructions

Start with [README.md](README.md) and [CONTRIBUTING.md](CONTRIBUTING.md). The installable,
harness-agnostic package is [`skills/tierly/`](skills/tierly/). Host integrations are separate
and optional.

- Preserve explicit opt-in. Normal prompts do not activate Tierly, access its config, or
  change the host's model, tools, permissions, or workflow.
- Workers default to tool-free proposals. The active model plans and reviews. Worker edits
  and checks require explicit authorization, exact native file permissions, one approved
  check, and host evidence. Fail closed when required controls are unavailable.
- Use native host capabilities. Do not add skill runtime dependencies, weaken permission
  boundaries, or expose credentials, chat history, or unrelated workspace data.
- Put product tests in [`tests/`](tests/). Keep tests and CI offline with respect to models.
  Verify scoped execution on Windows first, then Linux, then macOS. Report only what passed
  on the named host and platform. Use the [paired benchmark](benchmarks/PAIRED.md) for
  savings claims; ask before paid runs or publishing.
- Keep public docs, code, and CI independent of local notes, run logs, and credentials.
  Use a pull request for `main` and follow its required checks.

```bash
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```
