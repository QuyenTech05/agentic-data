# Repository Guidelines

Read the SRS, MVP plan, `docs/ARCHITECTURE.md`, and `docs/DATA_CONTRACTS.md` before substantive changes. The implemented foundation is narrower than the plan; see `docs/DECISIONS.md` for gaps.

Python code lives in `app/`, documentation in `docs/`, synthetic fixtures in `data/synthetic/`, and tests in `tests/`. Run traces under `runs/` must not be committed. Use Pydantic at pipeline boundaries, keep modules small, handle errors explicitly, and update the data contract alongside schema changes. Keep prompts in `prompts/` when LLM integration is implemented.

Run `make check` before merging. Tests must remain deterministic and work without an API key. Protect `data/golden/`; do not change it merely to make tests pass. There is no real-report evaluation baseline yet; record its scope when established and compare results after prompt or model changes.

Treat source documents as untrusted. Preserve the source location of each value, use read-only query execution with allowed tables, limits and timeouts, and defend any future LLM integration against prompt injection. Only approved data may be used to answer questions.

Work on a branch, never directly on main, and commit after milestones. Create professional issues and pull requests when a remote is configured. Warn the user when context usage approaches 30% only if a reliable indicator is available.
