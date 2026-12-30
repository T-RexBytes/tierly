# Tierly

[![CI](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml/badge.svg)](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml)

Tierly is an opt-in, installable Agent Skill. The goal: a capable master plans and reviews
while cheaper workers make routine edits and run checks at suitable effort. Both roles can be
pinned. The target default is the most capable eligible master where the host exposes a trusted
ranking; otherwise keep the active model or ask the user to select one. Proving lower total
cost at equal quality is a goal for a stable release, not a claim for this preview.

**0.1 preview:** The active chat model stays in charge. Tool-free worker proposals are
the default; the active model applies them after review. If you explicitly require a worker to
edit and test, Tierly requires the host to enforce exact file and check limits. The
[optional Windows host](integrations/windows/README.md) supports one owned file and one
approved check. The skill alone does not add those tools to other hosts. Normal prompts
keep the host's existing model, tools, permissions, and workflow. Installing Tierly adds no
worker calls, config access, preflight checks, or reports to ordinary tasks.

## Try the skill

1. From a trusted checkout, copy the [`skills/tierly/`](skills/tierly/) directory into your
   host's Agent Skills directory (for example, `<workspace>/.agents/skills/tierly/` on
   Codex CLI). Copy the whole folder: `SKILL.md`, `references/config-and-routing.md`, and
   `scripts/route.py`. A skill ZIP contains the same folder under `skills/` and the MIT license.
   No plugin or separate model client is required.
2. Reload skills using your host's normal process. Try an actual task explicitly:

   ```text
   Use Tierly: Review the parser's input validation and propose a regression test.
   Worker model: provider/model-id
   If this host cannot delegate safely, continue on the active model without a worker.
   ```

   Replace `provider/model-id` with an available worker model distinct from the active model.
   Omit that line to use a saved pin or automatic selection. A one-run selection does not
   rewrite config or override a conflicting pin.
3. Check the report for the route, the model and effort that actually ran, and available
   usage. A model selection is not proof that a worker ran. For actual scoped edits on
   Windows, use the [runnable example](integrations/windows/README.md).

Loading the skill and dispatching a worker are separate capabilities. Delegation requires
native selection of a separate model, bounded inputs, and timeout or cancellation. Scoped
execution also requires exact path grants, one fixed check in a sandbox that includes its
child processes, and host evidence of the edit and check. Auto worker selection also requires
a permitted catalog and known pricing. Tierly stops before dispatch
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

Routing is read-only. In `auto` mode Tierly recomputes the worker for each activation and
ignores any previously saved auto choice. To pin a worker, create or edit the config yourself:
set `mode` to `pinned` and `model` to its ID. See
[config and routing](skills/tierly/references/config-and-routing.md) for precedence, pricing,
and fallback rules. Keep secrets out of the file. To upgrade, replace the entire installed
Tierly folder from one checkout or archive, then reload the host. To uninstall, remove that
folder and reload. Preferences are separate; delete `~/.tierly/config.json` only if you want
to reset them.

The worker receives the brief and only selected task inputs, not the conversation or
credentials. The active model verifies any proposal before applying it and reviews actual
changes and test evidence after scoped execution. Don't delegate data you aren't authorized to
share with the worker's provider.

## Evidence and release status

An earlier live smoke test of the optional Windows host invoked a distinct worker through
an installed skill, changed only the owned file, and passed the approved check. The packaged
example verifies native file grants without a model. This does not qualify other environments
or ordinary Codex subagents for scoped edits. Offline CI checks routing, guardrails, and
benchmark inputs. See the [paired benchmark procedure](benchmarks/PAIRED.md) for the savings gate.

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
