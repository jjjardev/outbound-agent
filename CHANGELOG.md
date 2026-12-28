# Changelog

All notable changes to outbound-agent are documented here. Format based on
Keep a Changelog; versioning is semantic.

## [Unreleased]

## [0.7.0] - 2026-12-28

### Added
- Amendment 5 manual marks on the web index: every row has `Sent` and
  `Skipped` toggle controls backed by `POST /p/<id>/mark` and a new
  `prospect_marks` table (schema migration 4). Clicking the active mark
  clears it; the other switches directly. Marked rows get a whole-row
  strikethrough, the active control carries `aria-pressed="true"`, marks are
  visual-only and persist across group changes, and each change appends one
  `web` audit event (`mark` or `unmark`). Export gains per-prospect `mark`;
  purge deletes mark rows with counts/tombstones.
- Amendment 5 prospect tags: `discover` tags results from `--tag TAG` or the
  normalized `--query`, adds the run tag to deduped prospects, and supports
  multiple tags per prospect (`prospect_tags`, schema migration 4). Migration
  4 backfills existing discovery-source rows from `source_query` while
  `replies-paste` rows stay untagged. `discover --json` reports `tag` and
  per-prospect `tags`; the web index gains a Tags column, tag filter
  (`?tag=`, `web_default_tag`), `sort=tag`, and a detail `Tags:` line;
  export includes sorted `tags`; purge removes tag rows.
- Docs/guards: README, skill.md, HANDOFF, outbound.toml, and §13.6 document
  marks/tags, the new `web_default_tag` key, and the `tag` sort value.

## [0.6.3] - 2026-12-27

### Added
- Contract conformance pass: `selftest --json` emits the `{checks}` envelope;
  global flags (`--json`, `--config`, `--timezone`) are accepted before or
  after the action; `discover` reports `added`/`deduped`; `research` reports
  `tags`; `draft schedule` reports `scheduled_at`; `calendar propose` reports
  `slots`; `replies show` wraps `{reply}`.
- Coherence guards: `tools/check_version.py` also checks the `SKILL.md`
  metadata version and the newest `CHANGELOG.md` release heading; the new
  `tests/test_docs_coherence.py` pins the docs to the spec revision, contract
  hash, §13.6 key set, presets, and token rule.

### Fixed
- `draft add` refuses invalid (exit 2), suppressed (exit 1), and missing
  addresses; `send` exits 1 on zero approved drafts, skipped recipients, or
  throttle, refuses an unset `from_address` (exit 2), leaves a failed SMTP
  attempt pending, exits 1 with counts on a partial dispatch, and claims
  drafts transactionally so concurrent sends deliver once.
- `check` exits 1 on audit discrepancies and ignores confirmations tombstoned
  by purge; `--repair` replays missing events without hiding remaining extras.
- SMTP/IMAP connection failures and unusable vault paths exit 2 with an error
  envelope instead of a traceback; `replies label` defaults confidence to the
  stored classifier value; label/confirm unsubscribe adds a suppression;
  `replies poll` tracks folder/UIDVALIDITY and honors `List-Unsubscribe`.
- `queue --edit` runs the body-URL evidence check; duplicate `suppress add` is
  a no-op with a message; `suppress remove ID` accepts the documented
  positional id; unique audit event ids use UUID suffixes.
- `discover` skips an invalid address with a warning; `mx_check=true` performs
  a stdlib DNS MX lookup and warns-and-continues when it fails; `send` warns
  when `list_unsubscribe` is unset.
- Docs/coherence: `AGENTS.md` and `README.md` cite revision 29/Amendments 1-4;
  `skill.md` and `HANDOFF.md` document the §13.6 schema and token rule;
  `outbound.toml` lists the `night` preset and env mirrors; the 0.6.0 entry's
  spec reference is corrected to 3.132-3.152; skeleton leftovers removed.

## [0.6.2] - 2026-12-25

### Fixed
- Oversized-body web test raced the server's early 413 + Connection: close
  (BrokenPipeError under CI timing); the test now sends headers with a
  one-byte body. Server behaviour unchanged since 0.6.1 (test only, D357).

## [0.6.1] - 2026-12-25

### Added
- `serve.sh` at the skill root: the one-command launcher for the web UI
  (`./serve.sh [--host H] [--port N]` execs the engine's `serve` from the
  caller's directory), specified as Amendment 4 (D345-D356).
- Web UI `night` preset (dark theme) via `web_preset` / `?preset=night` (D344).

### Fixed
- Web UI startup banner lists the LAN URL a phone should open (outbound
  UDP source IP) even when hostname resolution yields only loopback.

## [0.6.0] - 2026-12-24

### Added
- Local web UI: `serve [--host H] [--port N]` runs a token-gated, stdlib-only
  HTTP server over the vault (spec 3.132-3.152, D272-D342). A phone on the
  same Wi-Fi can browse the TODAY-grouped prospect index, open a prospect
  with its copyable draft, dossier and evidence, and approve/skip/edit via
  POST forms. There is deliberately no send button; dispatch stays the
  throttled CLI `send`. Unset/0 ports scan upward from 8765; explicit ports
  fail hard when occupied; the token comes from `OUTBOUND_WEB_TOKEN`/the
  0600 secret file or is generated ephemerally at startup (printed once,
  never logged), exchanged once for an HttpOnly cookie.
- Harness-flexible behaviour: the bounded `web_*` config keys of spec 13.6
  (preset, landing, default group/query, sort, page size, columns, visible
  detail sections, footer, strict) are re-read per request, so the agent
  can retune the UI per user request by editing `outbound.toml` - no code
  edits, no restart for reloadable keys, last-good config on a bad edit.
  One-off overrides ride query parameters; host/port/token are never
  settable from the UI or query.

### Changed
- The action set gains `serve` (cumulative D28 + `outbox` + `serve`);
  NG-4/3.86/AC-104 are scoped to the pre-Amendment-3 surfaces (3.132).
- `DraftQueue.edit` gains a `body_text` parameter for the web edit route
  (CLI `--body-file` unchanged); web edits run the same body-URL evidence
  check as `draft add` (3.136-3.137).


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
