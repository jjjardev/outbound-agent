# HANDOFF

- Lane: `brownfield-extension` (spec/spec.md FROZEN revision 28, 343 decisions; Amendments 1-3 included)
- Stage and gate status: Stages 0/1 `FROZEN` (Amendment 3); Stage 2 build complete; pre-push sweep green; release v0.6.0 tagged at this commit
- Contract: `spec/spec.md` - SHA-256: `a6bce0666144ca30cef52a694d73f77e15e708fd256b1c12defc9957ed2cbe7f`
- Baseline pin: 356-test pytest suite (332 baseline + Amendment 3 web tests) + engine selftest (25 checks); spec gates PASS (verify-spec-outputs, spec-diff since D271, check_version at 0.6.0); Amendment 3 cold review rounds 1-6 ended at zero findings (spec/review-findings-a3.md)
- Open items: none OPEN in the contract. Amendment 2 deferred minors A2-65..A2-67 are recorded in spec/review-findings-a2.md.
- Next brief: Stage 7 target acceptance on a device/browser when the Oracle asks (`serve` on a phone is the natural first run)
- Environment facts: linux, Python 3.12.3, ruff 0.17.6, pytest; no real mail server (stdlib fake SMTP/IMAP); FlareSolverr available at localhost:8191; web UI smoke-verified against a real 115-prospect vault (auto-port scan, token exchange, grouped index, copyable detail)
- Open loops: no real SMTP/IMAP provider run; no live prospect-site acceptance; web UI not yet phone-tested by the Oracle (Stage 7)
- Last updated: 2026-12-24 by the opencode agent (Amendment 3 build and release)
