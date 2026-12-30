# Tierly

<img src="assets/tierly-logo.png" width="400" alt="Tierly: plan, delegate, verify">

[![CI](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml/badge.svg)](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml)

Tierly is an MIT-licensed, opt-in Agent Skill for delegating bounded work. The active model
plans and reviews. A distinct worker proposes changes by default; it can edit and run a
check only when you ask and the host enforces that scope. Ordinary prompts keep the host's
existing model, tools, and permissions. They do not read Tierly settings or start a worker.

## Install the preview

On Windows, start with the [project install and smoke test](integrations/windows/QUICKSTART.md).
Use a checkout or ZIP of the current `main` branch for the PowerShell installer. The
published alpha below predates the installer; you can still copy its skill by hand.

1. Download the skill ZIP from [v0.1.0-alpha.1](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.1)
   and verify it against the attached SHA-256 checksum. Or clone this repository and check out
   the release tag.
2. Copy the full [`skills/tierly/`](skills/tierly/) folder into your host's Agent Skills
   directory. For example, use `<workspace>/.agents/skills/tierly/` on Codex CLI. Keep
   `SKILL.md`, `references/config-and-routing.md`, and `scripts/route.py` together.
3. Reload your host and explicitly ask for Tierly on a task:

   ```text
   Use Tierly: Review the parser's input validation and propose a regression test.
   Worker model: provider/model-id
   If this host cannot delegate safely, continue on the active model without a worker.
   ```

   Replace `provider/model-id` with an available model distinct from the active model. Omit
   that line to use a saved pin or automatic worker selection. Check the result for the model
   and effort that actually ran. Selecting a worker is not proof that it ran.

To upgrade, replace the entire installed folder with one version and reload. To uninstall,
remove the folder and reload. Delete `~/.tierly/config.json` separately only if you want to
reset your preferences.

## What your host needs to support

| Workflow | Requirements |
| --- | --- |
| Install and load the skill | Agent Skills discovery. The skill adds no plugin, background service, or runtime dependency. The optional routing helper uses only Python's standard library. |
| Delegate a proposal | Native worker model selection, bounded task inputs, and a timeout or cancellation. The active model reviews the proposal and applies any approved changes. |
| Let a worker edit and test | Explicit authorization, exact file permissions, one approved check with sandboxed child processes, and host evidence of what ran. Start with the [optional Windows host](integrations/windows/README.md), which supports one existing file and one trusted Python check under native MXC. Use the full source archive or checkout for this path. |

If your host does not discover Agent Skills, attach or open `SKILL.md` and its routing
reference and use the instructions explicitly. This does not add worker tools to the host.

If the host cannot enforce required worker execution, Tierly stops before dispatch. It does
not switch the active model or pretend to have delegated. The Windows integration has a
live smoke result for one disposable fixture; the packaged example has a no-model scope
preflight. Ordinary Codex subagents and other platforms are not qualified for scoped
execution. Windows and Ubuntu CI run offline checks, not hosted model turns.

## Model preferences and data

`~/.tierly/config.json` is optional. You can pin the orchestrator and worker or keep the
orchestrator on `active` and choose the worker automatically. Auto selection requires a
permitted host catalog, trusted task eligibility at the supported effort, and known pricing.
The optional Windows host uses explicit pins; it does not infer eligibility from model names
or prices. Routing never writes settings or overrides a conflicting pin. See the
[config and routing reference](skills/tierly/references/config-and-routing.md) for the schema,
precedence, and fallbacks.

Keep secrets out of settings and worker inputs. A worker should receive only the task brief
and selected inputs, not the chat history or credentials. Delegate data only when you are
allowed to share it with the worker's provider.

## Contribute

See the [contributor guide](CONTRIBUTING.md) to build and test changes, or open an
[issue](https://github.com/T-RexBytes/tierly/issues) for bugs and feature requests. Report
vulnerabilities privately using the [security policy](SECURITY.md). The
[code of conduct](CODE_OF_CONDUCT.md) applies to all project spaces.

Lower total cost at equal quality has not been established for this preview. Use the
[paired benchmark procedure](benchmarks/PAIRED.md) to evaluate it. See the
[changelog](CHANGELOG.md) for release history and [LICENSE](LICENSE) for license terms.
