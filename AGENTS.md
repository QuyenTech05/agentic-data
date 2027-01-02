# Repository Guidelines

Read the SRS, MVP plan, `docs/ARCHITECTURE.md`, and `docs/DATA_CONTRACTS.md` before substantive changes. The implemented foundation is narrower than the plan; see `docs/DECISIONS.md` for gaps.

Python code lives in `app/`, documentation in `docs/`, synthetic fixtures in `data/synthetic/`, and tests in `tests/`. Run traces under `runs/` must not be committed. Use Pydantic at pipeline boundaries, keep modules small, handle errors explicitly, and update the data contract alongside schema changes. Keep prompts in `prompts/` when LLM integration is implemented.

Run `make check` before merging. Tests must remain deterministic and work without an API key. Protect `data/golden/`; do not change it merely to make tests pass. There is no real-report evaluation baseline yet; record its scope when established and compare results after prompt or model changes.

Treat source documents as untrusted. Preserve the source location of each value, use read-only query execution with allowed tables, limits and timeouts, and defend any future LLM integration against prompt injection. Only approved data may be used to answer questions.

Work on a branch and commit after milestones. After each commit, immediately push the work branch to GitHub and open or update its pull request targeting `main`, without waiting for a separate request. Run the repository checks and wait for GitHub checks and required reviews before merging. Use GitHub auto-merge when available. If it is disabled, wait for the checks and reviews, then merge the pull request directly once GitHub allows it. Confirm the merged state on GitHub before reporting completion. Address failed checks on the work branch and report any review or branch rule that blocks the merge. Keep direct pushes to `main` out of this workflow.

Create professional issues when a remote is configured. Warn the user when context usage approaches 30% only if a reliable indicator is available.

When Codex's context window usage reaches 35% or higher, automatically compact if the session supports it and usage is available. Preserve the user's goal, constraints, completed work, and pending steps in the summary. Resume the active task from that state immediately after compaction.

Use https://agentic-data-demo.vercel.app as the sole public demo URL. After merging each Fulfillment update into `main`, deploy the merged version to production on the existing Vercel project `agentic-data-demo`. Keep `APP_ORIGIN` set to that exact URL and verify sign-in there after deployment. Vercel may generate a unique URL for each build. Share only the production URL and do not create another project, domain, or alias.
