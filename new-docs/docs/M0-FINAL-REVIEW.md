# EDI M0 final review

Reviewed draft PR #2 against the accepted M0 plan, BRD, PRD, HLD, Pipeline, and D-10 through D-13. The review used the pre-hardening head `2734c08`.

| Finding | Assessment at review | Fix and requirement-to-test traceability |
|---|---|---|
| R-01 · P1 | **Confirmed.** An approved VND fact accepted raw `12` with normalized `13`. Unit and evidence checks did not relate the two amounts. | Exact signed Decimal times the declared unit multiplier must equal the stored normalized value. An approved snapshot requires a declared numeric format. BR-03, FR-06, AC-04, Pipeline VR-03. Tests cover a wrong amount, sign, locale, malformed raw token, multiplier application, and a large exact decimal. |
| R-02 · P1 | **Confirmed.** The endpoint checked file size before reopening the source for streaming. Same-size changes were invisible to that check. | After authorization, verify length and SHA-256 on a bounded snapshot and serve those same bytes. Missing and altered files return 404. BR-01, BR-07, FR-12, AC-17/20, D-12. PostgreSQL integration tests cover a same-size edit, missing file and successful source delivery after restoring the fixture. |
| R-03 · P2 | **Confirmed.** Some denied roles were recorded, but failed authentication, inaccessible scopes, unavailable targets, and last-admin refusals were missed. Existing role denials recorded an unverified request ID. | Migration 002 supports anonymous and redacted denials. Persist failures before returning the policy error. Include only verified actor and workspace where authorized. No requested resource IDs in new denied events. BR-13, FR-13, AC-17/20/28, D-11. PostgreSQL tests assert committed, redacted audit rows and credential-free anonymous entries. |
| R-04 · P2 | **Confirmed.** Company grouping compared issuer display strings, which allowed distinct aliases for the same company. | Resolve issuer aliases against an independently verified company registry and validate the manifest’s canonical ID before checking overlap or company count. FR-15, AC-23, D-13. Tests cover cross-split aliases, unknown aliases, conflicting registry entries, ID mismatches, duplicate report families and checksums, and company-count inflation. |
| R-05 · P2 | **Partly confirmed.** Cross-workspace denial, invalid pairing, expiry, and revocation already had coverage. Missing cases included disabled users, last-admin removal and demotion, concurrent membership changes, and unavailable or damaged originals. | BR-13, FR-12/13, AC-17/20/27/28. PostgreSQL tests exercise both last-admin operations, race a removal against a demotion via separate requests, and assert one active admin remains. The source test covers two real but mismatched document/version pairs, disabled users, and missing and modified files. |
| R-06 · P3 | **Confirmed.** The five legacy documentation deletions were unstaged at review start. | README and runbook distinguish legacy entry points from the EDI API, database and fixtures. None of the five legacy paths were staged or changed during remediation. NFR-07, D-12. Verify with `git diff --name-status -- docs` and `git diff --cached --name-status -- docs`. |

## Exit checklist

- [x] Accepted decisions, milestone boundaries, contracts, and operational policies are documented.
- [x] Local development auth is isolated from the production application entry point. Workspace permissions, revocation, and denied auditing are covered.
- [x] PostgreSQL migrations, replay, rollback, and runtime database privileges are checked.
- [x] Private originals fail closed when unavailable or altered. Approved fixture amounts reconcile exactly with the declared source format and unit.
- [x] Synthetic ground truth and manifest validation are reproducible. No real-report evaluation claim is made.
- [x] Production ingestion, OCR, LLM integration, RAG, and financial lookup remain outside M0.
- [x] Legacy documentation deletions are excluded from the hardening commit.
- [x] The project owner acted as the M0 finance reviewer and confirmed the catalog semantics and independently authored synthetic ground truth in the project conversation on 2026-12-12. This approval applies to M0 fixtures.

Run `make check` and `make check-edi`. The [PR checks](https://github.com/QuyenTech05/agentic-data/pull/2/checks) record clean-checkout CI. Verify usage rights and lock the company-disjoint real-report holdout before parser tuning. Freeze the scoring configuration and pipeline before scored M5 evaluation.

**Merge recommendation.** PR #2 is ready to merge after CI passes on the latest revision. The project owner has confirmed the remaining finance sign-off. The manifest and holdout remain gates before parser tuning.
