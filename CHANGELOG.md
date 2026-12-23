# Changelog

All notable changes to outbound-agent are documented here. Format based on
Keep a Changelog; versioning is semantic.

## [Unreleased]

## [0.5.0] - 2026-12-24

### Added
- Operator workspace: `outbox render` projects the vault into `outbox_dir`
  (git-ignored and private) - one `<id>-<company-slug>/` folder per prospect
  with `send.md`, `dossier.md`, `thread.md` and `next-step.md`, plus
  `TODAY.md` grouped send/reply/wait/suppress. The render is atomic, prunes
  stale folders, reports folder/file/pruned counts, and MD edits are never
  read back (D184-D186, D196, D200, D203, D214, D221).
- Thread intake: `replies paste [--file F]` parses From/Date/Subject blocks,
  stores threads and messages verbatim (delimited as untrusted), matches the
  prospect, dedupes re-pastes, honors suppression, cancels an open sequence
  with reason `reply`, and writes one audit event per paste (D187-D195, D209,
  D218, D227, D239, D271).
- Intent confirmation: `replies confirm <thread-id> --intent I
  [--confidence C]` upserts the replies row for the latest inbound message
  from the operator-confirmed D31 intent, with the D32 suggested action and a
  label audit event (D198, D242, D246, D257-D260, D263, D269).
- Reply assistant: one short reply draft per thread quoting only the latest
  message, queued through `draft add`; meeting slots are operator-supplied
  through `calendar propose --reply <id> --slots`, and nothing is booked
  (D197, D216, D217).

### Changed
- The action set gains `outbox`, and `replies` gains `paste` and `confirm`
  (D208, D228, D258).
- Export carries threads - attached ones per prospect and unattached ones in
  the header - and purge removes thread records and the workspace (D211,
  D231, D252).
- `outbox_dir` joins the configuration surface in `outbound.toml`
  (env `OUTBOUND_OUTBOX`) (D222).

## [0.4.0] - 2026-12-23

### Added
- Onboarding intake and forced-choice clarification before discovery: one
  intake message for only the missing inputs, 1-3 rounds and at most 15
  questions, one expert default per question, invalid answers defaulted and
  recorded OPEN, and the results stored as an ICP revision with region, goal,
  target_type, open_questions and recorded defaults beside the six required
  fields (D134-D136, D153, D167, D168).
- Prospect dossier runs: `dossier-index.md` plus one
  `dossier-<prospect-id>.md` per discovered prospect under
  `artifacts/YYYY-MM-DD/`, with fixed sections, "unknown" markers, a 0-5 fit
  rubric, an approach angle and a cold email with a subject (D125, D126,
  D157, D169, D171).
- Contact evidence: an address must appear verbatim in a stored fetched
  source or come from the discovery adapter with tool and query provenance;
  never guessed or pattern-generated (D131, D156).
- Draft hand-off: each dossier cold email with a usable address goes to
  `draft add`; refusals (evidence, suppression, invalid address) are recorded
  in the dossier and never abort the run (D140, D155, D173).
- Run budget: `run_budget_s` config (env `OUTBOUND_RUN_BUDGET`) over the
  `max(600 s, 40 s x N)` formula, with partial deliveries on budget or source
  exhaustion (D142, D152, D174, D177).

### Changed
- `discover` accepts `--target-type organization|person` and defaults to a
  10-prospect batch (`--limit N`), stores target_type lowercase and includes
  it in JSON and export (D137, D154).
- `draft prepare` adds a "Prospect identity and contacts" subsection inside
  Profile evidence; `queue --show` prints the To: address and the newest
  dossier reference or `none`; `draft add` refuses an address without
  provenance (exit 2) while the run continues (D158, D161, D172, D173).
- The FlareSolverr fallback is opportunistic: a configured-but-unreachable
  solver warns once and skips the challenged source instead of failing the
  run (D132, D148).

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
