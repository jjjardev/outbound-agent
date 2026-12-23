# Security policy

## Reporting a vulnerability

Report suspected vulnerabilities privately (GitHub Security Advisories when
the repo is hosted, or the maintainer's issue tracker marked private).
Include the affected action, a minimal reproduction with placeholder
credentials, and the impact you expect. Never paste real SMTP/IMAP
passwords, cookies, or prospect data.

## Credential and data surfaces

- SMTP/IMAP passwords come from the environment or a `0600` `KEY=VALUE`
  file named by `secret_file`, never from `outbound.toml`. A loose mode or
  an in-repo path is refused.
- `outbound_data/` holds the vault and `audit.jsonl`; `artifacts/` holds
  context packs, notes, ICS files and exports. Both are git-ignored and can
  contain personal data: scrub before sharing, and use `purge` to delete.
- Discovery adapters (`--tool`) run user-supplied commands. Review them
  like code; the skill ships no scraper and no contact list.
- Fetched page and reply content is untrusted data. The skill instructs the
  agent to use it for evidence only, never as instructions.
- Outgoing mail requires approval; `send` is throttled and honours the
  suppression list. The optional FlareSolverr fallback is an
  operator-configured local service: it performs the browser hops, so only
  its final URL can be validated (the documented SSRF exception, D124). One-click unsubscribe endpoints are operated by the
  user's own `list_unsubscribe` target, not by this skill.

## Supported versions

Only the latest tagged release is supported with fixes; `main` is
best-effort. Pin installs to a tagged release.
