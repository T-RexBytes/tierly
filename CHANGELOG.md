# Changelog

## Unreleased

- Added explicit planning, active-only and proposal-review requests with an active-model review card.
- Added the offline stock-native comparison planner and ledger report. The protocol requires native
  delegation in both stock control arms and in the Tierly arm; no live comparative result is claimed.
- Added a no-model Codex stock preflight and an offline notification extractor for candidate
  actor ledgers. Neither certifies child usage coverage or authorizes a live run.
- Added the optional Tierly Proof preview: a reproducible offline proposal replay, a versioned
  content-free receipt, and a validator that keeps replay, live dispatch, and unknown results distinct.
- Added a separate opt-in Windows/Codex proposal command with an isolated, tool-free worker.
  It returns a proposal for active-model review and never applies edits or runs the proposed check.
- Added a model-free local profiler to separate Python process startup from receipt and replay work.
  The portable skill ZIP and its runtime requirements are unchanged.

## [0.1.0-alpha.2](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.2) — 2026-12-30

Windows-first preview. Skill discovery and removal were verified on Windows in Codex CLI,
Pi, and Claude Code. Scoped execution remains limited to the optional one-file Codex/MXC
bridge and now requires `--execute`. No broader execution or savings claim.

- Check the release ZIP in Windows and Ubuntu CI: exact files, no extras, source bytes match.
- Added a project-local PowerShell installer and Windows guide for native discovery and
  file-based use. Scoped bridge runs now require `--execute` in addition to activation.
- Updated the Tierly logo in the README and added a GitHub social preview image.
- Updated installation, contribution, and security reporting guidance for the public repository.
- Ignored local harness state and generated skill release archives.
- Required trusted task eligibility for automatic worker selection. Unrepresentable cost
  estimates now fall back instead of raising an error.
- Added frozen fixture and grader fingerprints to paired records. Unconfirmed dispatch
  stays unknown and cannot be priced as a no-op.

## [0.1.0-alpha.1](https://github.com/T-RexBytes/tierly/releases/tag/v0.1.0-alpha.1) — 2026-12-30

First public pre-release. The skill ZIP and SHA-256 checksum are attached to the release.

- Added the opt-in Agent Skill and versioned model config. The active model plans and reviews;
  the preview worker returns bounded proposals by default.
- Added a separate Windows host for one owned file and one approved check under native MXC.
  A live smoke test passed; this is not a portability or savings result.
- Made routing read-only so automatic selection cannot overwrite current or concurrent pins.
- Added a Windows quickstart and a no-model scope preflight. Replacement text uses bounded
  stdin; interruption evidence distinguishes a request from a confirmed stop.
- Kept automatic worker selection behind host permissions, supported effort, and known prices.
- Added a three-task paired benchmark with cost and quality checks. Missing or incomplete
  evidence does not count as savings.
- Added offline CI on Windows and Ubuntu. Scoped worker execution beyond the optional
  Windows host and total-cost savings are not verified.
