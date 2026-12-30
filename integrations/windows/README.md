# Optional Windows host

Tierly remains one portable Agent Skill. This separate host runs it with the native Codex
app server and Microsoft Execution Containers (MXC). Codex CLI 0.180.0 and Python 3.10+
are needed. Use an existing ChatGPT subscription session on a Windows device that supports
MXC. No API key fallback, host setting edits, install hook, or sandbox fallback.

Use a **disposable copy** of a workspace. This first version supports one existing UTF-8
file (8,000 bytes max) and a separate, trusted Python check file. Use standard Python modules
and open or import the owned file by its explicit path. Directory listing and third-party
packages are not available. Do not point it at confidential data or an active
worktree. Review the literal request, file, check, and model pins before passing them to this
host. The worker cannot choose paths, supply a command, or change the check. The check runs
with the two files read-only and without network access under the native MXC policy.

1. Copy `skills/tierly/` into `<workspace>/.agents/skills/tierly/`. Leave the script in this
   checkout. Prepare `<workspace>/store.py` and a trusted `<workspace>/check_store.py`.
2. Invoke the separate host with the user's opt-in request and both model IDs:

   ```powershell
   python integrations/windows/run.py --workspace D:/work/projects/tierly-check `
     --owned store.py --check check_store.py --master <master-model> --worker <worker-model> `
     'Use Tierly: Refactor Store lookup, preserving its behavior. Have the worker edit and test it.'
   ```

   Replace the model placeholders with distinct IDs from your account. The host attaches the
   installed skill to the master turn and exposes one bounded delegation action. The master
   plans and reviews; the worker gets only the approved file, brief, and two scoped actions.
   Native events and the check's exit code are returned as JSON. A request without the literal
   `Use Tierly: ` prefix exits before loading config or starting the host; handle that ordinary
   request in your usual chat. The bridge checks subscription headroom before dispatch.
3. Review the disposable workspace's diff and JSON evidence. Failed or interrupted runs can
   leave a partial edit. Nothing is automatically copied back, committed, or retried.

This is one opt-in Windows path, not support for the ordinary Codex subagent CLI, other hosts,
or other operating systems. This gate does not measure savings. The frozen cost benchmark
requires a broader matched setup than this one-file host.
