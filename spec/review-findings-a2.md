# Amendment 2 cold review - deferred minors at freeze

Round 8 verdict: ready to freeze. Deferred with reasons (TAM allows minors/nits at the Freeze Gate):

- A2-65 | minor | 3.130 reply quote convention is not defined. Deferred: the reply block is agent-authored prose; the delimiter covers the quoted source text, and a convention can be pinned in skill.md without a contract change.
- A2-66 | minor | threads.subject/updated_at recompute on append is unstated. Deferred: implementation detail, covered by the all-duplicate rule (D239) and testable in the build.
- A2-67 | nit | context_ref thread:<id> is not written by a rule. Deferred: it is an internal selector detail the builder implements with 3.110.

All other findings across rounds 1-8 were fixed (D208-D271).
