# Security policy

This policy covers the T-RexBytes/tierly repository.

## Supported versions

Tierly is an unreleased preview. Report issues in the current skill under `skills/tierly/`.

## Reporting a vulnerability

Open a private advisory at
<https://github.com/T-RexBytes/tierly/security/advisories/new>.

Please do not open a public issue. Use GitHub's private vulnerability reporting on this
repository ("Security" tab → "Report a vulnerability"). Include steps to reproduce, the Tierly
version, and the impact.

You can expect an acknowledgement within 7 days and a status update within 14 days.

## In scope

- Prompt injection that makes a Tierly agent act on instructions found in files, tool output or
  web content.
- Any way Tierly widens permissions, bypasses permission prompts, or changes user configuration.
- Worker inputs exposing unrelated files or credentials.
- Tierly affecting sessions or work without an explicit invocation.

## Out of scope

- Vulnerabilities in a host or model provider (report those to their owners).
- Cost overruns without a security impact (open a normal issue).
