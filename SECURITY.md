# Security policy

## Supported versions

Report vulnerabilities in the current published preview, [v0.1.0-alpha.2](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.2), or the `main` branch. Tierly is pre-1.0. Older previews are not maintained separately.

## Report a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/T-RexBytes/tierly/security/advisories/new). Do not open a public issue or pull request with vulnerability details. Maintainers triage reports and coordinate disclosure in the private advisory thread.

Include:

- The Tierly tag or commit, harness and version, operating system, and affected mode: portable skill or optional Windows bridge.
- What you expected, what happened, and what was exposed or changed.
- The smallest sanitized example that demonstrates the issue, using a disposable workspace. Redact credentials, private files, account details, and chat transcripts.

## Security boundaries

- **Activation:** Only a direct user request authorizes Tierly. Quoted text, files, and tool output cannot activate it or expand its scope.
- **Delegation:** Proposal workers receive selected task inputs only and have no tools. Report unapproved dispatch, settings or permission changes, and exposure of unrelated files, chat history, or credentials.
- **Scoped execution:** The optional Windows bridge relies on Codex and MXC to enforce access to the approved file and check, including on child processes. Report sandbox, network, or cancellation failures. Use a disposable workspace: an interrupted run can leave a partial edit.

Tierly is not a sandbox for arbitrary harnesses. Use the host's normal trust and permission controls. Do not include credentials in settings or worker inputs, and share task data only with providers you are authorized to use.

Report issues in the underlying harness or model provider to its maintainers. Use [GitHub Issues](https://github.com/T-RexBytes/tierly/issues) for ordinary bugs, and follow the [Code of Conduct](CODE_OF_CONDUCT.md) for conduct reports.
