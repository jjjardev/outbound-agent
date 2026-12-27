# Amendment 5 — cold review findings and dispositions (non-normative)

Round 1 (cold reviewer, 2026-12-27): 4 blockers, 6 majors, 6 minors, 0 nits. All ACCEPTED and revised:

- F-01 blocker — 3.165 contradicted tags/config additions. Fixed: 3.165 rewritten to allow the named `discover --tag`, `web_default_tag`/`web_sort=tag`, new tables, and export fields (D374, D379).
- F-02 blocker — 3.159/D362 "no web_* key" contradicted `web_default_tag`. Fixed: scoped to the mark feature; D374 records the tag scope and D370 adds the tag config (D374).
- F-03 blocker — 3.145/AC-156 column sets contradicted 3.171/AC-205/AC-206. Fixed: 3.145 and AC-156 scoped to Amendment 3/revision 28; D375 reconciles the column sets.
- F-04 blocker — mark route/write path conflicted with 3.136/3.137. Fixed: 3.136 names `ProspectMarks.toggle`; 3.137 gains `POST /p/<id>/mark` with a 302-to-`/` exception; D376 records reconciliation.
- F-05 major — audit/DB "one transaction" impossible. Fixed: 3.162 defines DB-commit-first then audit append, failure paths for DB and audit, and 3.149 rendering; D376.
- F-06 major — tag filter/config reconciliation missing. Fixed: 3.141/3.143/3.144/3.146 amended in place; 3.172/3.173 define normalization, validation, sentinel, filter order, override; D377.
- F-07 major — `all` tag sentinel collision. Fixed: `all` reserved and rejected by normalization/`--tag`/`--query`; 3.166/3.167, AC-237/238, D377/D378.
- F-08 major — replies-paste/discovery tag contradiction and edge cases. Fixed: 3.168 tags deduped prospects regardless of `source_tool`; 3.169 backfill excludes replies-paste, handles NULL source_tool and empty/`all`; D378.
- F-09 major — purge/FK order and tombstones. Fixed: 3.163/3.174 require child-before-prospect deletion with counts/tombstones; D378; AC-255..AC-258.
- F-10 major — untested tag filter/sort MUSTs. Fixed: added AC-243..AC-261 covering default filter, all/empty, unknown tag, dropdown, active line, override, multi-tag first tag, id tiebreak, help/§13.6.
- F-10/F-11 minors — covered by new ACs AC-219..AC-262; AC-201 includes `--query q`; discover tag edge ACs added.
- F-12 minor — unasserted mark-route/timestamp/outbox/detail/export MUSTs covered by AC-219..AC-262; inactive `aria-pressed` convention defined in 3.159.
- F-13 minor — timestamp format pinned to UTC RFC 3339 with `Z`, switch updates `marked_at`, backfill `created_at` pinned; 3.157/3.162/3.166/3.169, AC-231/232/242, D378.
- F-14 minor — §15 status updated to confirmed abstract + round 1 dispositioned, round 2 pending.
- F-15 minor — base §2 Data Model, §5.2 discover syntax, §5.3 export/discover shapes updated in place; D379.
- F-16 minor — D359/D362 scope corrections recorded in D374 with `supersedes: D359, D362`.

Round 2 (same reviewer, 2026-12-27): 0 blockers, 0 majors, 7 minors, 5 nits; prior F-01..F-16 all addressed. Dispositions:
- R2-01 fixed: query-derived `all` exits 2 naming `--query`; §15.4 row and AC-238 align.
- R2-02 fixed: AC-263..AC-266 assert schema constraints/FK/NOT NULL/`user_version` 4.
- R2-03 fixed: AC-267..AC-269 assert DB failure no-audit/3.149 error path and stderr for audit failure.
- R2-04 fixed: AC-232 reworded as current UTC clock assignment; AC-270 requires injectable clock.
- R2-05 fixed: AC-271 asserts escaped tag rendering on index, dropdown, active filter line.
- R2-06 fixed: AC-272 asserts combined filter order q → group → tag → sort → pagination slice.
- R2-07 fixed: 3.163/3.174 define purge `deleted` keys and tombstone payload `{table, rows}`; AC-273/274.
- R2-08 fixed: AC-275 asserts discovery-inserted tag `created_at` RFC 3339 `Z`.
- R2-09 fixed: §13.6 `web_default_tag` note reworded and cites D377.
- R2-10 fixed: 3.162 makes `ProspectMarks.toggle` DB-only and the web layer append the single audit event.
- R2-11 fixed: AC-198 says "during the migration backfill".
- R2-12 DEFERRED (nit): spec.md exceeds the 102400-byte pruning budget warning, which is pre-existing on the frozen revision-29 baseline (already present before Amendment 5); pruning historical frozen sections is out of this amendment's scope and would require a separate pruning amendment.

Round 2 verdict: no blocker or major remains; increment contract ready to freeze at revision 30 with R2-12 recorded as deferred.
