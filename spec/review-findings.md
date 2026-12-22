# Cold review findings (Stage 0/1, pre-freeze)

One read-only cold-context pass over `spec/spec.md` + `spec/decisions.md` +
`spec/open-questions.md`, 2026-12-22. Fixed shape:
`id | severity | where | finding | why it matters | suggested resolution`.
Adjudication is the last column (accept = revise in the next revision;
ask = needs an Oracle decision first).

| id | sev | where | finding | why it matters | suggested resolution | adjudication |
|---|---|---|---|---|---|---|
| R-01 | blocker | §1.2 NG-1; §3.4 3.16; §2 audit; D30, D35 | Approval is a plain CLI command with no proof of human origin; the harness agent can approve and send its own drafts. | NG-1 promises a human approves every message, but the agent holds approve/send power; with untrusted content in context this collapses to auto-send. | Require a human-origin approval artifact, record actor=human, add injection containment; or amend NG-1 explicitly. | ASK |
| R-02 | blocker | §3.3 3.13; §3.4 3.15; §9 DC-3; AC-4, AC-6; D19 | No citation syntax exists for evidence: the body must not carry tags, yet `draft add` must refuse bodies citing absent evidence, and `evidence_refs` has no format. | The MUST is not implementable or testable; AC-4/AC-6 are unfalsifiable. | Define the canonical evidence reference, body citation form, matching algorithm, refusal output; make AC-4 single-behavior. | ACCEPT |
| R-03 | blocker | §2 replies/sends; §3.4 3.19; §3.5 3.20-3.22; AC-11, AC-12 | No rule maps an inbound message to a prospect or thread; Message-ID generation, unmatched replies, IMAP folder/UID cursor, read state, raw_ref storage are undefined. | Follow-up suppression and unsubscribe attribution silently fail on a mapping miss. | Specify Message-ID at send, thread matching via References/In-Reply-To with sender fallback, unmatched quarantine, UIDVALIDITY/UID state, threaded fixtures. | ACCEPT |
| R-04 | major | §3.2 3.7; §3.3 3.12; AC-2 | The SSRF guard checks host text only: no per-hop resolution, redirects, IPv6 ranges, 0.0.0.0, 127/8, metadata names, encoded IPs; AC-2 tests only three strings. | Ingest fetches arbitrary remote content; the tested guard stops nothing real. | Resolve and validate every hop, pin the address, cap redirects, cover v4/v6 private ranges and metadata names, add rebinding tests. | ACCEPT |
| R-05 | major | §4 | The error matrix omits resource exhaustion (disk full, read-only dir, corrupt/locked vault), SMTP loss (unreachable, auth, timeout), invalid config, unsupported Python, adapter timeout, empty/loading states. | The Builder has no contract for half the failure modes the template requires. | Add rows with exit code, state guarantee and message; test them. | ACCEPT |
| R-06 | major | §4; §3.4 3.18; D35 | "A send is either recorded or not" is impossible over SMTP: a crash between server acceptance and DB commit leaves an unrecorded send, and a retry duplicates it. | The atomicity claim is false, and duplicate sends are exactly what send safety should prevent. | Write a pending attempt row before SMTP, confirm after, reconcile on restart, never auto-resend a pending attempt. | ACCEPT |
| R-07 | major | §3.4 3.17; AC-9; §2 artifacts; §3.5 3.23; D15 | Throttle windows undefined (rolling vs calendar, timezone), and jitter has no injectable clock/RNG so AC-9 is slow and flaky. | Limits vary by machine and boundary; tests are nondeterministic. | Rolling windows over UTC `sends.ts`, one configured timezone for display/artifacts/ICS, injectable clock/sleep/RNG. | ACCEPT |
| R-08 | major | §3.5 3.23; §2 meetings; AC-13; D33 | `calendar propose` has no slot input or ICS profile (UID, DTSTAMP, TZID, ORGANIZER, ATTENDEE, METHOD); `booked`/`declined` have no producing command. | The action cannot be implemented; the model has unreachable states. | Define the input flags, the exact ICS profile, and either drop booked/declined or add a mark command. | ACCEPT |
| R-09 | major | §3.4 3.19; §2 drafts; D16 | No scheduling model for the follow-up: no scheduled_at, delay rule, creation command, or cancel triggers. | Follow-ups can never be timed or sent consistently. | Add sequence state and scheduled_at, a default delay, the creation flow, cancel triggers, tests. | ASK (delay); rest ACCEPT |
| R-10 | major | §2; D25, D26 | The data model contradicts D25/D26: no sequences table, no FTS5 over notes; no PK/FK/unique constraints, enums, current-revision pointer, or FTS fallback. | The schema authority disagrees with frozen decisions; idempotency rests on unspecified constraints. | Reconcile §2 with D25/D26, add constraints, enums, current-revision rule, FTS fallback. | ACCEPT |
| R-11 | major | §2 files; §3.6 3.25; §9 DC-4; §4; D10, D34 | Config surface undefined: no TOML keys/defaults, env var names, 0600 file format, or precedence. | The Builder must invent the interface; the error row cannot be implemented. | Add a config schema table (key, default, env var, secret) and make the template normative. | ACCEPT |
| R-12 | major | §3.1 3.5; §3.4 3.16; §3.6 3.26; §3.7 3.28; AC-18; D28 | CLI surface largely undefined: stats/check/suppress have no behavior; draft add cannot name a prospect; research/prepare inputs, queue --edit, export path, send ordering, selftest content unspecified. | AC-18 requires skill.md to document a parser the contract never defines. | Add a per-action CLI appendix (syntax, flags, inputs, stdout, exit codes). | ACCEPT |
| R-13 | major | §3.6 3.26; AC-14; §2; D20, D37 | "All prospect data" undefined for export/purge: artifacts, audit, raw replies, resume text may retain PII; append-only audit conflicts with deletion. | The delete promise can pass while PII remains; the two guarantees contradict. | Define scope per table and file, artifact cleanup, audit tombstone, retention, per-surface counts. | ACCEPT |
| R-14 | major | §3.3 3.11; §2 sends; §3.4 3.18; D21, D31 | Address/deliverability missing: no email validation, no MX option, no From/Reply-To/List-Unsubscribe headers, no bounce/DSN detection despite the bounce intent and suppression list. | Invalid addresses and bounces are normal; sequence continues to bad addresses, reputation suffers, bounce intent is unusable. | Validate at ingest and queue, define bounce parsing and auto-suppression (hard/soft), require identity headers, test with fixture bounces. | ACCEPT |
| R-15 | major | §3.5 3.21; §2 replies; D31, D32 | Intent set not enumerated in the spec; `replies label` syntax/values/invalid behavior undefined; confidence scale and suggested_action undefined. | The Builder cannot validate labels or populate the columns. | Enumerate the nine intents, define the label command and validation, confidence 0-1, suggested_action semantics. | ACCEPT |
| R-16 | major | §7 | AC coverage incomplete and some ACs are not single-claim: no AC for 3.7, 3.9, 3.17 dry-run/jitter, 3.18 receipt, 3.22 opt-out, 3.24 telemetry, 3.25 secrets, 3.26 JSONL, 3.27 append-only, 3.28 docs, PT-3, --edit; AC-4 is dual; AC-9/AC-19 name no clock/fixtures/host; AC-12 bundles four claims. | Rules without ACs cannot be accepted or regressed; multi-claim ACs cannot fail cleanly. | One AC per MUST (or a traceability check), split multi-claim ACs, name fixtures and the injectable clock. | ACCEPT |
| R-17 | major | §5; §3.3 3.12-3.13; §3.5 3.21; D9 | Fetched pages and replies are untrusted content fed to the agent that holds approve/send authority; no rule treats them as data, delimits them, or requires human confirmation for state changes. | Prompt injection through a prospect page or reply can drive approval or sending. | Mark fetched content untrusted in artifacts, never follow its instructions, human confirmation for state changes, injection corpus in tests. | ACCEPT |
| R-18 | major | §3.2 3.6; §1.1 G-1; D4, D9 | Profile synthesis undefined: `profile build` must derive stack/projects/ICP with no LLM, but no algorithm, input format, repo rules, or agent-supplied path is defined. | The engine cannot derive an ICP deterministically; AC-1 could pass on a stub or the builder quietly calls the agent. | Define deterministic derivation and repo scan, or add a `profile set --kind icp --file` agent path, with fixtures. | ASK |
| R-19 | major | §3.3 3.10-3.11; AC-3; §2 prospects; D5, D14 | Discovery adapter contract undefined: MCP result schema and field mapping, CLI script invocation/output, MCP-first precedence; prospects has source_tool but not query. | `discover` and AC-3 cannot be implemented or tested; provenance has nowhere to live. | Define the adapter schema, CLI contract, precedence, provenance fields; fixtures for both. | ACCEPT |
| R-20 | minor | §8; AC-19; D40 | PT-1 names an undefined "reference host", AC-19 an undefined "fixture set"; PT-3 has no AC. | Performance targets are not measurable. | Define host profile and fixtures; add an AC for PT-3. | ACCEPT |
| R-21 | minor | decisions.md header | Header says "provisional name - see OQ-1" but D24 fixed the name and there is no OQ-1. | Stale text contradicts a locked decision. | Remove the parenthetical. | ACCEPT |
| R-22 | minor | decisions.md D17; §6; G-4 | D17 (terminal queue) is marked superseded only in the index; no supersession entry cites it, and G-4 still cites D17. | Two authorities for the approval model. | Append a correction entry citing D17; drop it from G-4. | ACCEPT |
| R-23 | minor | §3.2 3.8; D27 | EPUB acceptance is not in D27; the optional libraries are unnamed. | Unrecorded behavior; the Builder cannot map dependency to format. | Log a decision for EPUB or remove it; name the libraries. | ACCEPT |
| R-24 | minor | §2 audit; §3.6 3.27; AC-15; D37 | Audit exists twice (SQLite table and JSONL) with no authority or mirroring rule; AC-15 does not say which is checked. | The two logs can diverge. | One authoritative store; test it. | ACCEPT |
| R-25 | minor | §3.4 3.17; §3.5 3.22; AC-10; §2 suppressions; D36 | Suppression semantics incomplete: domain matching (subdomains?), case normalization, trigger, removal, purge interaction. | The do-not-contact list can over-block or miss. | Specify the matching algorithm and lifecycle; test subdomain and case. | ACCEPT |
| R-26 | minor | §3.6 3.25, 3.27; D34, D37 | Secret handling unenforced: 0600 not checked, audit/--json not required to redact, TOML-secret behavior undefined. | The MUST has no consequence; a secret can leak. | Validate file mode, redact audit fields, define the TOML-secret error. | ACCEPT |
| R-27 | minor | §3.4 3.17; D8 | No locking/claim rule for concurrent invocations: two sessions can both pass the throttle and send one draft twice. | Single-operator does not mean single-process. | Claim drafts in a transaction; lock around the throttle check; concurrency test. | ACCEPT |
| R-28 | minor | §2 artifacts; §3.4 3.14; §3.6 3.26 | Artifact formats undefined (context pack, research note, export JSONL shape); no source size limits. | The agent consumes these artifacts; the format is contract. | Define formats and size caps. | ACCEPT |
| R-29 | minor | §5; AC-20; D2, D39 | The layout omits tests/ and tools/ from D2; AC-20 does not check the MIT LICENSE or public-repo packaging. | Shipped layout decisions are not in the contract or acceptance. | State the repo layout; add a license/packaging check. | ACCEPT |
| R-30 | minor | §3.1 3.3-3.4; AC-16; §9 DC-2 | The JSON envelope is undefined (schema, fields, error object) and it is unclear whether argparse usage errors emit JSON. | AC-16 cannot be tested without a schema. | Define the envelope and covered paths. | ACCEPT |
| R-31 | nit | §3.6 3.24; §3.3 3.12 | The "no network except ..." list omits research, which fetches pages. | The rule contradicts another MUST. | Include research (or define fetch to cover it). | ACCEPT |
| R-32 | nit | §4 | "No config file: create the default and exit 2" is a write side effect on a failing run with no decision behind it; no init action exists. | Surprising; the run's continuation is undefined. | Decide create-and-continue or refuse-without-writing; log it. | ACCEPT |
| R-33 | nit | §1.2 NG-2; §3.3 3.10; D22 | The no-LinkedIn/no-purchased-list boundary applies only to the skill's own code; a user MCP adapter could do either, unstated. | The non-goal is silently violable through the adapter. | State adapters are user-supplied, the skill ships no scraper or list, provenance is the user's responsibility. | ACCEPT |

Totals: blockers 3, majors 16, minors 11, nits 3.
Adjudication: 30 accepted, 3 need an Oracle decision first (R-01, R-09 delay, R-18).

## Round 2 (revision 3) - dispositions

No blockers; the 4 new majors (N-01..N-04) and the cheap minors were fixed in revision 3 (D71-D80).

## Round 3 (revision 4) - the cap

No blockers; 2 majors (M-01 dispatch scheduling, M-02 header values) and the cheap
minors were fixed in revision 4 (D81-D90). Three minors are DEFERRED at the
3-round cap (D91), each with its reason:

- M-09 (audit crash window): needs a replay/rebuild design; a partial fix would
  be worse than the documented window.
- M-10 (purge/export partial failure): needs a resume contract; destructive
  semantics deserve their own review round.
- M-12 (config precedence test): no global CLI flag overlaps a config key yet;
  the env > TOML half is testable, the CLI half needs a flag decision.

Freeze with these deferred requires the Oracle's recorded reason (the loop cap
is reached); otherwise the Oracle extends the loop by one round.

