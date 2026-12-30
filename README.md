# Tierly

[![CI](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml/badge.svg)](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml)

Tierly is an opt-in, installable Agent Skill. The goal: a capable master plans and reviews
while cheaper workers make routine edits and run checks at suitable effort. Both roles can be
pinned. The target default is the most capable eligible master where the host exposes a trusted
ranking; otherwise keep the active model or ask the user to select one. The release must prove
lower total cost at equal quality. Windows first, then Linux, then macOS.

**Unreleased preview:** The active chat model stays in charge. Tool-free worker proposals are
the default; the active model applies them after review. If you explicitly require a worker to
edit and test, Tierly requires the host to enforce exact file and check limits. The
[optional Windows host](integrations/windows/README.md) supports one owned file and one
approved check. The skill alone does not add those tools to other hosts. Normal prompts do
not activate Tierly.

## Try the skill

1. From a trusted checkout, copy the [`skills/tierly/`](skills/tierly/) directory into your
   host's Agent Skills directory. Keep `SKILL.md`, `references/config-and-routing.md`, and
   `scripts/route.py` together. No plugin or separate model client is required.
2. Reload skills using your host's normal process. Try an actual task explicitly:

   ```text
   Use Tierly: Review the parser's input validation and propose a regression test.
   Worker model: provider/model-id
   ```

   Replace `provider/model-id` with an available worker model distinct from the active model.
   Omit that line to use a saved pin or automatic selection. A one-run selection does not
   rewrite config or override a conflicting pin.
3. Check the report for the route, the model and effort that actually ran, and available
   usage. A model selection is not proof that a worker ran.

Loading the skill and dispatching a worker are separate capabilities. Delegation requires
native selection of a separate model, bounded inputs, and timeout or cancellation. Scoped
execution also requires exact path grants, one fixed check in a sandbox that includes its
child processes, and host evidence of the edit and check. Auto worker selection also requires
a permitted catalog, known pricing, and permission to save config. Tierly stops before dispatch
if you require worker execution and the host cannot enforce it.
Tierly can stay on the active model when the task allows it. It does not silently change
the chat model or fake a worker call. The optional routing helper uses only the Python standard library. Hosts
without Python can follow the same routing rules manually.

## Model config and data

Config lives at `~/.tierly/config.json` under your home directory. This is the default shape:

```json
{
  "schema_version": 1,
  "orchestrator": "active",
  "worker": { "mode": "auto", "model": null }
}
```

On successful auto-setup, Tierly saves the selected worker and keeps the mode `auto` so it
can revalidate the choice. To pin a worker, set `mode` to `pinned` and `model` to its ID. See
[config and routing](skills/tierly/references/config-and-routing.md) for precedence, pricing,
and fallback rules. Keep secrets out of the file. Remove the skill directory and reload to
uninstall; delete `~/.tierly/config.json` separately if you also want to remove preferences.

The worker receives the brief and only selected task inputs, not the conversation or
credentials. The active model verifies any proposal before applying it and reviews actual
changes and test evidence after scoped execution. Don't delegate data you aren't authorized to
share with the worker's provider.

## Evidence and release status

The optional Windows host passed a live smoke test: an installed skill invoked a distinct
worker, only the owned file changed, and the approved check exited 0. This covers one disposable
fixture on that host, not the ordinary subagent CLI, other environments, or savings. Offline CI
checks routing, guardrails, and benchmark inputs. See the [paired benchmark procedure](benchmarks/PAIRED.md)
for the savings gate.

In the archived experiment, a two-task pilot estimated **$0.60 with Tierly vs. $0.37 without**,
with both variants passing 2/2. That result belongs to the retired prototype, not this preview.

## Develop locally

```bash
python -m pip install -r requirements-dev.txt
python scripts/validate_repo.py
python -m pytest -q
python benchmarks/paired_benchmark.py --dry-run
```

See the [contributor guide](CONTRIBUTING.md).
MIT, copyright Sourish Panda. See [LICENSE](LICENSE).
