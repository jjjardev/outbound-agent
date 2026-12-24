# Amendment 3 — cold review findings and dispositions (non-normative)

Round 1 (cold subagent, 2026-12-24): blocker 2, major 14, minor 5, nit 3.

| id | severity | disposition |
|---|---|---|
| A3-01 | blocker | ACCEPTED — 3.132 scopes AC-74/AC-129, AC-139 asserts cumulative set (D317) |
| A3-02 | blocker | ACCEPTED — AC-141 banner exception, 3.135/3.150 aligned (D329) |
| A3-03 | major | ACCEPTED — port provenance rule rewritten in 3.134/AC-140/§13.5/§13.6 (D318) |
| A3-04 | major | ACCEPTED — body_text edit API specified in 3.137 (D319) |
| A3-05 | major | ACCEPTED — web-layer evidence + suppression gates in 3.136, AC-144 (D319) |
| A3-06 | major | ACCEPTED — 3.46 scoped in 3.132, literal key named (D320) |
| A3-07 | major | ACCEPTED — global-slice pagination defined in 3.138/3.141, AC-142/145 (D321) |
| A3-08 | major | ACCEPTED — 3.109 selector + no-draft rendering in 3.139, AC-143 (D322) |
| A3-09 | major | ACCEPTED — evidence-link set defined from schema in 3.139 (D323) |
| A3-10 | major | ACCEPTED — rendered controls required in 3.139, asserted in AC-143 (D324) |
| A3-11 | major | ACCEPTED — POST semantics pinned in 3.137 (fields, cap, auth-first) (D326) |
| A3-12 | major | ACCEPTED — path basenaming + plain-500 catch-all in 3.149 (D325) |
| A3-13 | major | ACCEPTED — token floor + threat model in 3.135 (D329) |
| A3-14 | major | ACCEPTED — reloadable vs startup-only enumerated in 3.143 (D327) |
| A3-15 | major | ACCEPTED — footer conditioned on web_footer in 3.146, AC-146 (D328) |
| A3-16 | major | ACCEPTED — AC-152..157 added, columns enumerated, HANDOFF restored (D330) |
| A3-17 | minor | ACCEPTED — selftest pin stated in 3.151/AC-151 (D331) |
| A3-18 | minor | ACCEPTED — manual AC-158 for the reporting duty (D332) |
| A3-19 | minor | ACCEPTED — GET-only exchange redirect preserving params in 3.135 (D329) |
| A3-20 | minor | ACCEPTED — AC-149 automated (D333) |
| A3-21 | minor | ACCEPTED — D315 (0.6.0) and D316 (PT-6 numbers) recorded |
| A3-22 | nit | ACCEPTED — audit alias for history in §13.6 (D334) |
| A3-23 | nit | ACCEPTED — 3.152 traces D281/D287/D297/D309 (D335) |
| A3-24 | nit | ACCEPTED — copy-handler carve-out in 3.145 (D330) |

Round 2: pending (same reviewer session).

Round 2 (same reviewer): blocker 0, major 0, minor 9, nit 1. All ACCEPTED:
R2-01 citation realignment (D336); R2-02 signals extraction (D337); R2-03 suppressed precedence (D337);
R2-04 empty-slice rendering (D338); R2-05 empty env = unset (D338); R2-06 banner token + cookie on non-GET (D339);
R2-07 AC-159 forced faults (D339); R2-08 approve-control suppression condition (D337);
R2-09 content-type parameters + Connection: close (D339); R2-10 data-preset hook, AC-141 wording (D336).

Round 3: pending (same reviewer session).

Round 3 (same reviewer): blocker 0, major 0, minor 3, nit 0. All ACCEPTED (D340):
R3-01 D337/D338/D339 threaded into 3.139/AC-143, 3.134/AC-145, 3.135/3.137.
R3-02 Connection: close extended to every pre-body-read rejection in 3.137.
R3-03 AC-144 asserts charset acceptance + Connection: close on 401/413; AC-141 asserts non-GET cookie.

Round 4: pending (same reviewer session).

Round 4 (same reviewer): blocker 0, major 0, minor 2, nit 0. All ACCEPTED (D341):
R4-01 citation threading at AC/table layer (D333/D338/D339/D327 placed).
R4-02 AC-144 close-on-all-pre-body-rejections; AC-153 tokenized envelope URLs.

Round 5: pending (same reviewer session).

Round 5 (same reviewer): blocker 0, major 0, minor 0, nit 1 (R5-01: (D340) missing at 3.137/AC-144). ACCEPTED — citations added under existing D340.

Round 6: pending narrow confirmation (same reviewer session).

Round 6 (same reviewer): R5-01 addressed; final scan clean. Verdict: blocker 0, major 0, minor 0, nit 0 — ZERO CONCERN. Frozen at revision 28 (D342).
