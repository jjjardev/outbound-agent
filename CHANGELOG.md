# Changelog

All notable changes to outbound-agent are documented here. Format based on
Keep a Changelog; versioning is semantic.

## [Unreleased]

## [0.3.0] - 2026-12-23

### Added
- `SKILL.md` marketplace entry, so the skill installs with
  `npx skills add jjjardev/outbound-agent` (spec D123).
- FlareSolverr fallback for challenge pages (D124): config-gated
  (`solver_enabled`, `solver_url`, `solver_urls`, `solver_timeout`), endpoint
  fallback, and the solver's final URL re-validated by the URL guard.

### Fixed
- The URL guard now resolves once, validates every address, and pins the
  validated address for the connection (no rebinding window), with local
  fixture tests for the happy path and a redirect to a private host.
- A hard bounce now auto-suppresses the matching prospect (soft bounces
  are recorded without suppression), and every stored reply is audited.
- `skill.md` documents the global flags, the configuration surface and
  the intent-to-action mapping, and the contract test now checks
  parser-to-manual flag coverage in both directions.

## [0.1.0] - 2026-12-22

### Added
- Initial release: a portable, CLI-native agent skill for developer outbound.
- Single-file Python engine (`outbound_agent.py`) with 15 actions: profile,
  discover, research, draft, queue, send, replies, calendar, suppress,
  export, purge, stats, check, selftest, version.
- Per-hop URL guard (private/loopback/link-local/metadata refused), SQLite
  vault with `user_version` migrations, TOML config with env and CLI
  precedence, and JSONL audit.
- Approval before send, rolling throttle, suppression list, two-phase send
  records, IMAP reply matching, and ICS proposals (never booked).
- `AGENTS.md` / `skill.md` / `README.md` agent contract, MIT license, and a
  pytest suite with stdlib fake SMTP/IMAP servers.
- `tools/check_version.py` and a GitHub Actions selftest workflow.
