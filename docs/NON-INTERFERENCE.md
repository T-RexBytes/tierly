# Non-interference guarantees (historical)

These were the guarantees of the former Tierly plugin. Loading Tierly had to change nothing in a
Claude Code session except when it was invoked. The manifests are gone, so nothing loads from this
repo; the prototypes in [examples/orchestration/](../examples/orchestration/README.md) are plain
Markdown and have no effect on their own. The table records the design as built. The IDs match
[BUILD-SPEC.md](BUILD-SPEC.md) section 6.

## Guarantees

| ID | Guarantee | Mechanism | Was checked by |
|---|---|---|---|
| N1 | Tierly ran only when invoked | `disable-model-invocation: true` on the skill, so Claude could not load it on its own and its description stayed out of context | CI |
| N2 | No hooks | The plugin shipped no `hooks/hooks.json`, no `hooks` manifest key, and no `hooks` in skill or agent frontmatter | CI |
| N3 | No session-wide side effects | No plugin `settings.json`, monitors, MCP servers, LSP servers or `bin/` executables | CI |
| N4 | Tierly's agents were not used for normal work | Each agent description began "Internal to the tierly plugin. Do not select this agent unless dispatched by /tierly" | CI |
| N5 | The user's MCP tools and skills stayed available | Agents restricted tools with `disallowedTools` only (never a `tools` allowlist); the skill had no `disallowed-tools` | CI |
| N6 | No probing | Tierly never ran web, network or shell actions for its own purposes. Reconnaissance was Read/Glob/Grep inside the project. Task-required shell or web actions were listed in the plan with a reason | CI (rule present) + manual check |
| N7 | Configuration was never touched | No edits to settings, permissions, env vars, MCP config, hooks, other plugins or skills | CI (rule present) + manual check |
| N8 | The model override ended with the run | The skill's `model: opus` applied to the turn that invoked it only | manual check |
| N9 | No stray files | Plan and report lived in the conversation; only task files were written | manual check |
| N10 | Bounded cost | Agents could not spawn agents (`Agent` was denied) | CI |
| N11 | Permission prompts were respected | No `permissionMode`; denied actions were not retried another way | CI + manual check |

## Why there were no hooks at all

Plugin hooks register when the plugin loads and fire on their events for every session, whether
or not a plugin skill is used. Hooks declared in a skill's frontmatter register when the skill is
invoked and stay registered for the rest of the session. Either kind would affect work outside
Tierly, so Tierly used neither. The cost of this choice: the report showed an estimated cost index
instead of measured usage (see BUILD-SPEC item V1).

## What Tierly used

- One skill and six subagents, all inside the plugin.
- Standard tools in the session, under the existing permission rules.
- AskUserQuestion to approve the plan, when available.

## Reporting a violation

If a reconstruction of these prototypes affects anything outside an explicit invocation, that is
a serious bug. Open an issue with the "Bug report" template and include what you ran and what
changed.
