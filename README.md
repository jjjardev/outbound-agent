# outbound-agent

A portable, CLI-native AI agent skill for developer outbound: it turns your
portfolio URL, local repositories, and resume into a profile and Ideal Client
Profile, finds matching prospects through your own MCP or CLI tools, researches
them, drafts evidence-backed pitches for your approval, sends them throttled,
and triages replies.

Local-first and single-operator. The engine never sends anything unapproved.

## Install as a skill

```bash
npx skills add jjjardev/outbound-agent
```

Then start a fresh agent session and ask it to find clients for you.

## Quick start

```bash
python3 outbound_agent.py --help
python3 outbound_agent.py profile build --url https://you.dev --repo . --resume cv.md
python3 outbound_agent.py discover --query "backend hiring philippines" --tool "my-search-cli"
python3 outbound_agent.py queue --list
```

The full pipeline and the exact rules are in `spec/spec.md` (the contract);
`skill.md` is the operating manual; `AGENTS.md` is the session trigger.

## Layout

- `outbound_agent.py` - the single-file engine and CLI.
- `outbound.toml` - configuration template (no secrets).
- `skill.md` / `AGENTS.md` / `README.md` - the agent contract.
- `tests/` - pytest suite (fake SMTP/IMAP, no real mail).
- `tools/` - maintainer helpers.
- `spec/` - the frozen contract and decision log.
- `outbound_data/`, `artifacts/` - runtime state and deliverables (git-ignored).
- `.github/workflows/` - CI; `CHANGELOG.md`, `SECURITY.md`, `HANDOFF.md` -
  release notes, security policy, and session handoff.

## Development

```bash
python3 -m pytest -q
ruff check .
python3 outbound_agent.py selftest
```

License: MIT (see `LICENSE`).
