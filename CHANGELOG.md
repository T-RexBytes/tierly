# Changelog

This file records the history of the Tierly experiment. Entries are dated snapshots. There were no
releases and no version tags, and there is no version stream to follow.

## 2026-12 — Research snapshot

- Removed the Claude Code plugin manifests: the marketplace manifest and the plugin manifest. The
  repo is now a non-installable research snapshot.
- Moved `plugins/tierly/` to `examples/orchestration/`, renamed `SKILL.md` to `orchestrator.md`,
  and stripped its frontmatter.
- Rewrote the README to lead with the measured pilot result.
- Deleted the maintainer handoff notes.

## 2026-11 — 0.1.0 work (never released)

### Added

- Orchestrator procedure with triage gate, four-axis scoring, hard floors, profiles, plan
  approval, watcher review and escalation ladder.
- Agents: scout, worker, builder, builder-plus, architect, watcher.
- Routing table `tiers.json` and rubric `ROUTING.md`.
- Non-interference guarantees N1–N11 with static checks in CI.
- Repository validator, pytest suite, CI workflows, benchmark harness with seed tasks.
- Documentation: MVP, build spec, non-interference, savings model, pricing snapshot, bridges
  design, troubleshooting, contribution guides.
- Behavioral eval cases E1–E6, E9 and E10 for the plugin eval command, with graders.
- Benchmark harness options `--repeat` and `--baseline-effort`. Reference-solution overlays,
  generic tests, the `inventory` fixture and tasks T03–T10.
- Benchmark `--auth subscription` mode and a `--max-cost-usd` cap, with a usage-limit stop.
- Monthly Dependabot updates grouped by ecosystem. Text files use LF line endings.
- A brand icon and wordmark, and a manual check list.
- The full code of conduct in `CODE_OF_CONDUCT.md`.

### Changed

- Routing clarifications with the same score bands. Score before triage and apply the same
  watcher rule to direct dispatch and full orchestration. Read-only scout lookups never
  escalate to a tier that can write. The `builder-plus` watcher fallback is review-only.
- Fixes from live evals. Print the one-line plan before direct dispatch and ask one clarifying
  question when needed. Label the cost index as an estimate for dispatched work only, excluding
  the orchestrator's own Opus usage.
- The procedure reports instructions embedded in files, marks denied steps as blocked, and never
  skips required watcher reviews. It stops when its agents are unavailable.
- Distribution was GitHub-only, through the repo's own marketplace, with no directory listing.
- Current routing used Opus at medium effort for the orchestrator and Sonnet at high effort for
  the watcher. The compact routing card was checked by the validator against `tiers.json`.

### Measured

- Pilot on tasks T03 and T06, one run per task per configuration: current Tierly cost $0.60
  against $0.37 for plain Opus, about 1.6 times more, at the same pass rate (2 of 2). See
  `docs/BENCHMARK-RESULTS.md`.
