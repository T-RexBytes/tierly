# Security policy

## Supported versions

Tierly is pre-1.0. Report vulnerabilities affecting the current published preview,
[v0.1.0-alpha.1](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.1), or `main`.
Older previews are not maintained separately.

## Report a vulnerability privately

Use [GitHub private vulnerability reporting](https://github.com/T-RexBytes/tierly/security/advisories/new)
for this repository (Security → Advisories → Report a vulnerability). Do not post details in a
public issue, pull request, or comment.

Include the Tierly tag or commit, host and operating system versions, what happened, what
should have happened, and the impact. A small, sanitized example is helpful. Do not include
credentials, private files, or unredacted transcripts. Maintainers will triage reports in the
private thread and coordinate disclosure there.

## Scope

- Activation without an explicit user request, including activation triggered by untrusted
  files, tool output, or worker output.
- Unapproved worker dispatch, access to unrelated data, exposure of credentials or chat
  history, or changes to settings or permissions without authorization.
- Failure to enforce the optional Windows host's authorized file scope, fixed check, or
  cancellation boundaries.

Report vulnerabilities in the underlying host or model provider to its maintainers. Use
[GitHub Issues](https://github.com/T-RexBytes/tierly/issues) for ordinary bugs or cost concerns
without a security impact, and the [code of conduct](CODE_OF_CONDUCT.md) for conduct reports.
