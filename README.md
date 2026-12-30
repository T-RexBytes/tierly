# Tierly

<p align="center">
  <img src="assets/tierly-logo.png" width="400" alt="Tierly: plan, delegate, verify">
</p>

[![CI](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml/badge.svg)](https://github.com/T-RexBytes/tierly/actions/workflows/ci.yml)

Tierly is an opt-in [Agent Skill](https://agentskills.io/specification) for delegating a bounded task. Your active model plans and reviews. When the harness supports safe delegation, a different model returns a proposal for the active model to verify. Worker edits and tests require separate authorization and native enforcement. Ordinary prompts use your existing workflow and do not read Tierly settings or start a worker.

**Current release:** [v0.1.0-alpha.2](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.2), a Windows-first preview. The skill is portable; worker capabilities depend on the harness.

## Try Tierly Proof from source

**Delegate one bounded task, keep the primary model in charge, and see what actually ran.**
The unreleased [Tierly Proof preview](integrations/proof/README.md) shows that workflow in
under a minute. It runs offline, with no account, model, or project setup:

```sh
python integrations/proof/cli.py demo
python integrations/proof/cli.py demo --json | python integrations/proof/cli.py verify -
```

The demo uses a synthetic proposal. The optional Windows source integration can also request
one real, tool-free Codex proposal. The content-free receipt distinguishes replay, unverified
dispatch, and an observed proposal. A receipt is not an attestation or proof of review.

## Install Tierly

1. Download the skill ZIP from the [release](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.2) and verify it against the attached SHA-256 checksum. Alternatively, check out the release tag and use [`skills/tierly/`](skills/tierly/).
2. Copy the **entire `tierly` directory** into your harness's documented project skills directory. Do not copy only `SKILL.md` or add an extra `skills` level. The installed directory should contain:

   ```text
   tierly/
   ├── SKILL.md
   ├── references/config-and-routing.md
   └── scripts/route.py
   ```

3. Reload the harness or start a new session in the project. Confirm that `tierly` appears in the skill list if the harness exposes one.

| Harness | Project destination |
| --- | --- |
| Codex CLI or Pi | `<project>/.agents/skills/tierly/` |
| Claude Code | `<project>/.claude/skills/tierly/` |
| Another Agent Skills harness | `<its documented project skills directory>/tierly/` |
| No compatible skill discovery | Open or attach [`SKILL.md`](skills/tierly/SKILL.md) and the [routing reference](skills/tierly/references/config-and-routing.md). This makes the instructions available but does not install a skill or add worker tools. |

The [Windows quickstart](integrations/windows/QUICKSTART.md) covers the optional PowerShell installer and tested harness versions. Use the full **Source code (zip)** for the installer; the smaller skill ZIP is sufficient for a manual copy. Installing the portable skill requires no Tierly plugin, service, credentials, or runtime dependencies. The optional routing helper uses Python's standard library.

### Ask your agent to install it

Paste this into your agent with your project open:

```text
Install Tierly for this project from https://github.com/T-RexBytes/tierly.
Follow the README's Install Tierly steps and use this harness's documented
project skills directory. Copy the complete skills/tierly folder as tierly/.
Do not change settings, permissions, or global files. If Tierly is already
installed, ask before replacing it. Report the destination and whether the
harness discovered it; if discovery is unavailable, say so. Do not run a worker.
```

If the harness cannot install files, copy the folder yourself. If its discovery rules are unclear, check its documentation rather than guessing a directory. On Windows, discovery and removal passed in Codex CLI, Pi, and Claude Code. OpenCode did not discover Tierly in the tested locations; use the file-based workflow there.

## Use Tierly

Tierly does not replace your harness's native delegation. Its added workflow is a bounded
handoff: define what the worker gets, review what came back, and show what the active model
verified before applying anything.

```text
Use Tierly: Plan the handoff for this bug. Do not dispatch.
Use Tierly: Review this proposal against the repository. Do not dispatch. Show the review card.
Use Tierly: Implement this fix on the active model only. Do not delegate.
```

Each example is a separate chat request. The review card separates the **Decision**,
**Verified**, and **Remaining** items. Explicit no-dispatch requests do not consult worker
routing preferences. These are skill instructions for the active chat, not flags for the
separate native proposal or edit commands.

For a native worker proposal, make a direct request:

```text
Use Tierly: Review parser.py and propose one regression test. Do not edit files or run tests.
If this harness cannot delegate safely, give me the proposal on the active model instead.
```

Add `Worker model: <model-id>` on its own line to request an available model distinct from the active model. Otherwise Tierly uses a saved pin or considers automatic selection when the harness provides trusted evidence of availability, permissions, suitability at the requested effort, and pricing. Tierly does not change your model pins or silently switch models. See [configuration and routing](skills/tierly/references/config-and-routing.md).

A proposal worker gets only the selected task inputs and cannot use tools. The active model verifies the proposal and only applies changes the user has authorized. If no safe worker route is available, Tierly uses the active model only when you allow it; otherwise it stops before dispatch. Check the harness's action log for what ran. A selected model is not proof of dispatch.

### Optional: scoped worker edits on Windows

The [Codex/MXC bridge](integrations/windows/README.md) is separate from the portable skill. It supports one existing UTF-8 file and one trusted Python check in a disposable workspace. Run the no-model preflight first. A live run requires a direct Tierly request, `--execute`, and two distinct model pins. Installing the skill does not give ordinary Codex subagents or other harnesses these capabilities.

## Upgrade or uninstall

To upgrade, move the old `tierly` folder outside the skills directory and copy in the complete new version. To uninstall, remove only the installed `tierly` folder. Reload the harness after either change. Keep `~/.tierly/config.json` unless you also want to reset your Tierly preferences.

## Project resources

- [Contributing](CONTRIBUTING.md) and [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md) and [public issue tracker](https://github.com/T-RexBytes/tierly/issues)
- [Changelog](CHANGELOG.md), [MIT license](LICENSE), and [paired benchmark method](benchmarks/PAIRED.md)

CI runs offline checks. Skill discovery does not prove live delegation, and this preview does not establish lower total cost at equal quality. The [stock-native comparison](benchmarks/native_default/README.md) tests a separate question: whether Tierly improves on a harness with its own delegation still available. The study planner and synthetic report run offline; live comparison results are not yet established.
