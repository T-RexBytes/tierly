# Tierly on Windows

Use the same skill on Windows across Agent Skills hosts. Loading the skill is not proof
that a host can delegate. You do not need Python, an API key, or admin access to copy the
portable skill. Your harness still needs its own normal model access.

## Install for one project

Use a project you trust. Start with a disposable copy when testing. From a full Tierly
source ZIP or checkout, open PowerShell in the Tierly directory:

```powershell
$project = 'C:\path\to\your\existing-project'
.\integrations\windows\install.ps1 -Workspace $project
```

For Claude Code, add `-Layout Claude`. The installer copies three files, starts no host,
and will not overwrite an existing installation. It does not change execution policy.
If PowerShell blocks the script, use the file-copy method below instead.

From the skill-only ZIP, copy the whole `skills\tierly` folder to the right **project**
location with File Explorer. Do not copy `SKILL.md` on its own or rename `tierly`.

| Harness | Project destination |
| --- | --- |
| Codex CLI, Pi | `.agents\skills\tierly\` (installer default) |
| Claude Code | `.claude\skills\tierly\` (`-Layout Claude`) |
| Other Agent Skills hosts | Use the skill directory documented by that host. Use the default installer only if it reads `.agents\skills\`. |
| No Agent Skills discovery | Attach `SKILL.md` and `references/config-and-routing.md` to the chat, or ask it to read those two files. Follow the text workflow; this does not install a skill. |

Open a new session in the project. Use your host's normal trust flow. If your host exposes
a skill picker, look for `tierly`. On Pi, `/skill:tierly Use Tierly: ...` explicitly loads
it and passes the activation text. On Claude Code, use `/tierly Use Tierly: ...` if plain
text does not load it. For updates, move the old `tierly` folder out of the skills directory,
copy the new folder, and restart. Remove just that folder to uninstall. Do not remove other
skills or `~/.tierly/config.json` unless you also want to reset your own Tierly preferences.

### If Codex reports a failed hook

The portable Tierly install does not add or run Codex hooks. Use the failing event's
hook source and command to identify its owner. For example, a user-level `PreToolUse`
or `PostToolUse` command calling an Oh My Codex shim is managed by Oh My Codex,
not Tierly. Troubleshoot that hook separately; reinstalling Tierly won't repair it.
To test for a hook-free Tierly install, use a fresh disposable project and check that only
`.agents/skills/tierly/` was added. Leave hook trust and sandbox settings unchanged.

## Try it without granting worker writes

Start with a harmless named file in a disposable project. First send a normal request that
quotes `Use Tierly:` as text. Expect the normal answer, no Tierly report, and no worker call.
Then send:

```text
Use Tierly: Review labels.py and propose one useful regression test. Do not edit or run tests.
Worker model: <distinct model ID from this host>
If this host cannot delegate safely, give me the proposal on the active model instead.
```

Use a real worker ID. To test only the active-model path, omit that line and explicitly
add `Do not start a worker`. Read the host's action log if it has one. The result should be one tool-free proposal from a
confirmed worker, or an explicit fallback with no worker. Neither should modify files or run
tests. A selected model ID or a chat message saying a worker ran is not evidence of dispatch.
If the host cannot confirm dispatch, Tierly reports it as unknown.

If your host cannot make a safe worker call but you want two models, ask the active model
for a short brief, take it to a separate chat yourself, and bring the proposal back for review.
Share only selected, non-sensitive task inputs with the other chat. Ask for a proposal only.
This is a manual handoff, not a Tierly dispatch or sandbox.

## What can edit and run checks?

The [optional Codex/MXC bridge](README.md) is the verified Windows path for one existing
file and one trusted Python check in a disposable workspace. It requires its own no-model
preflight and explicit `--execute` opt-in. Other hosts must prove equivalent native controls
before they can perform scoped worker edits. Do not weaken permissions to make a worker run.
If execution is required and the host cannot enforce it, stop. If the user allows fallback,
use proposals or stay on the active model. There is no universal execution or savings claim.

## Windows verification

Tierly appeared once after installation and disappeared after removal in Codex CLI `0.180.0` (`skills/list`), Pi `1.12.0` (`get_commands`), and Claude Code `2.1.339`
(initialization command list). These checks used clean project and profile folders, started
no model turns, and did not create Tierly preferences. OpenCode `2.7.0` did not list the
skill in the tested project locations; use the file-based workflow or verify your host's
own discovery path. This is a discovery result, not a verdict on all OpenCode versions.

Windows PowerShell `5.1` and PowerShell `7.7.1` both installed the skill into the disposable
Codex example. The MXC preflight passed, quoted requests stayed inactive, and requests
without `--execute` could not start the execution path. The scoped live smoke for the
existing one-file bridge is separate. Discovery of the skill in another host does not
qualify worker execution in that host.
