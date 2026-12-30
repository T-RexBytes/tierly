# Optional Windows host

Tierly remains one portable Agent Skill. This separate host runs it with the native Codex
app server and Microsoft Execution Containers (MXC). Codex CLI 0.180.0 and Python 3.10+
are needed. Use an existing ChatGPT subscription session on a Windows device that supports
MXC. No API key fallback, host setting edits, install hook, or sandbox fallback.

Use a **disposable copy** of a workspace. This first version supports one existing UTF-8
file and a separate, trusted Python check file (8,000 bytes each, both UTF-8). Use standard Python modules
and open or import the owned file by its explicit path. Directory listing and third-party
packages are not available. Do not point it at confidential data or an active
worktree. Review the literal request, file, check, and model pins before passing them to this
host. The worker cannot choose paths, supply a command, or change the check. The check runs
with the two files read-only and without network access under the native MXC policy.

## Try it from PowerShell

Run from the repository root (clone or extract the full source archive; a skill-only ZIP
does not include the Windows host).

1. Copy the example and install the matching skill into a fresh disposable workspace:

   ```powershell
   $workspace = Join-Path ([IO.Path]::GetTempPath()) ("tierly-" + [guid]::NewGuid())
   New-Item -ItemType Directory -Path $workspace | Out-Null
   Copy-Item integrations/windows/example/*.py $workspace
   .\integrations\windows\install.ps1 -Workspace $workspace
   $scope = @('--workspace', $workspace, '--owned', 'labels.py', '--check', 'check_labels.py')
   python integrations/windows/run.py @scope --preflight
   ```

   Expect `"preflight": "passed"` and `"dispatched": false`. This verifies the two native
   file permission profiles without starting a model, running the example checker, or modifying either file.
   Run it directly from PowerShell, not as a shell tool inside another agent sandbox.
   If the bridge reports `probe failed (exit ...)`, it could not verify the file grants.
   A nested sandbox can prevent MXC from starting; retry the no-model preflight from
   PowerShell with the same disposable workspace and keep the bridge's MXC checks enabled.
   If it reports `did not enforce the expected file grants`, the probe observed a
   permissions mismatch. In either case, don't run `--execute` until preflight passes.
2. Invoke the host with `--execute`, the opt-in request, and explicit pins. The flag
   authorizes the named edit and check; use normal chat for proposals.

   ```powershell
   $master = Read-Host 'Master model ID'
   $worker = Read-Host 'Distinct worker model ID'
   python integrations/windows/run.py @scope --execute --master $master --worker $worker `
     'Use Tierly: Make label_key strip surrounding whitespace before lowercasing. Have the worker edit labels.py and run the approved check.'
   ```

   Replace the model placeholders with distinct IDs from your account. The host attaches the
   installed skill to the master turn and exposes one bounded delegation action. The master
   plans and reviews; the worker gets only the approved file, brief, and two scoped actions.
   Native events and the check's exit code are returned as JSON. Replacement bytes go
   through bounded stdin, not process arguments. A request without the literal
   `Use Tierly: ` prefix exits before loading config or starting the host; handle that ordinary
   request in your usual chat with its existing permissions. The bridge checks subscription
   headroom before dispatch.
3. On success, look for `edit_owned` and `run_check`, each with `exit_code: 0` and the
   same `owned_sha256`. The check also records `check_sha256`. The host verifies the
   replacement bytes before and after the check, and again after master review. A raw
   exit code without these checks is not a verified result. Use a workspace nobody else
   is changing during the run; byte comparisons are not locking or sandbox enforcement.
   Read `$workspace\labels.py` and compare it with the original example. Failed or interrupted runs can
   leave a partial edit. Cancellation request, acknowledgment, and terminal status are separate
   evidence. Without a terminal status, remote cancellation is unconfirmed. Nothing is
   automatically copied back, committed, or retried.

For an optional **tool-free proposal** through the native app server, see the
[Tierly Proof preview](../proof/README.md#try-a-native-proposal-on-windows). It is separate
from this edit/check command. For active-only use and other installation layouts, see the
[Windows quickstart](QUICKSTART.md).

This is one opt-in Windows path, not support for the ordinary Codex subagent CLI, other hosts,
or other operating systems. This gate does not measure savings. The frozen cost benchmark
requires a broader matched setup than this one-file host.
