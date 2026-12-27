# Parallel build partition (pilot, stress run)

> Historical record of the 2026-12-22 parallel-build pilot (spec revision 10).
> Not a current contract; see `HANDOFF.md` and `spec/spec.md` for today's state.

- Lane: `greenfield` - parallel build lane, opt-in.
- Contract: `spec/spec.md` (FROZEN, revision 10).
- Integrator: the harness (main context) - sole writer to shared surfaces and sole merger.
- Override: 2026-12-22, the Oracle asked for maximum fan-out ("spawn many swarm as you can"); the pilot cap of 2 is overridden to 5. Reason: stress-test the lane. Recorded, not invented.

| Subagent | Module | Write scope | May read | Interfaces consumed | Baseline |
|---|---|---|---|---|---|
| A | test harness | `tests/fake_servers.py`, `tests/test_fake_servers.py` | whole repo | `tests/conftest.py`, `spec/spec.md` | `90d936d` |
| B | vault/config tests | `tests/test_config.py`, `tests/test_vault.py` | whole repo | `outbound_agent.py` (Config, Vault), `tests/conftest.py` | `90d936d` |
| C | CLI surface tests | `tests/test_cli.py` | whole repo | `outbound_agent.py` (build_parser, main) | `90d936d` |
| D | skill contract test | `tests/test_skill_contract.py` | whole repo | `skill.md`, `outbound_agent.py` (build_parser) | `90d936d` |
| E | maintainer tools | `tools/check_version.py`, `tests/test_tools.py` | whole repo | `outbound_agent.py` (VERSION) | `90d936d` |

## Shared surfaces (harness-only, never edited by a subagent)

`outbound_agent.py`, `tests/conftest.py`, `outbound.toml`, `ruff.toml`, `AGENTS.md`, `skill.md`, `README.md`, `spec/`, `PARTITION.md`.

## Rules

- Each subagent works in its own git worktree (`/tmp/opencode/tam-pilot/<name>`) and commits there (`scope: <name>`).
- Out-of-scope writes are rejected by `scripts/scope-check.py` in the TAM skill folder.
- Not-yet-implemented contract behavior is marked `pytest.mark.xfail(reason=..., strict=False)` and declared as a gap in the receipt - never silently skipped.
- Integration: serial merges, `ruff check .` after each merge, `python3 -m pytest -q` at the end.
- Benchmark: wall clock from spawn to integrated green sweep; tokens are not exposed by this host (recorded as not metered); integration defects and rework are counted.
