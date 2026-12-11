# M0 foundation review and implementation plan

The existing Python prototype offers deterministic regression tests, PDF layout examples, Decimal validation, and a fixed-grammar baseline. Its runtime database role is privileged and its schema lacks workspace and document ACLs. Retain it on its existing database. The EDI drafts govern new work. [Accepted decisions](adr/README.md) specify the milestone boundaries.

M0 delivers a local foundation and a fixture-only financial contract test. M1 owns ingestion, M2 owns review and publication, and M3 owns structured lookup. M0 has no financial demo CLI, enterprise SSO, group synchronization, OCR, retrieval, or models.

| Task | Dependencies | Requirements and acceptance |
|---|---|---|
| M0-01 Docs | First | BR-13, FR-13, FR-15. Document milestone gates in all five sources and link D-10–D-13. |
| M0-02 Database and CI | 01 | NFR-04/06/07/11. Run transactional migrations on isolated PostgreSQL 16. Replay is unchanged, failed migration rolls back, runtime cannot perform DDL, and cross-workspace keys fail. |
| M0-03 Identity | 02 | FR-13, AC-27. Provider returns verified issuer/subject. Development tokens expire and can be revoked. The regular app rejects the dev provider and the dev launcher rejects non-loopback requests. |
| M0-04 Authorization | 02–03 | BR-13, AC-17/20/28. Admins assign roles and explicit grants. Every protected route checks membership and resource. Revocation applies on the next request. Removing membership removes grants. |
| M0-05 Source storage | 02, 04 | BR-01/07/13, AC-02/17/20. Store bounded, checksum-verified immutable bytes. Test authorized download, same-document duplicate writes, and rollback. |
| M0-06 Fixture contracts | 01 | BR-02–11, AC-04–09/22. Test exact Decimal, sign, period, locator, and source eligibility with two fictional companies. Keep fixture review/lookup in tests. |
| M0-07 Evaluation readiness | 02–06 | FR-15, AC-23, NFR-06–08. Validate a company-disjoint manifest before tuning and separate synthetic evidence from later benchmark scores. |

## Security and data contracts

The identity provider has no EDI permissions. The application resolves its subject and authorizes the current role and grant. Even an admin needs a document grant to download bytes. The development launcher binds 127.0.0.1 and disables proxy headers. Protected routes return 401 for invalid identity and 404 for inaccessible sources. Admin actions within the caller's own workspace require the admin role. Audit stores safe identifiers and outcomes; exclude credentials, file contents, and raw queries.

Versioned Pydantic contracts carry the catalog version, financial context, raw lexeme and unit, exact Decimal string, and value/period/unit evidence. Stock dates and flow intervals are distinct. PDF page indexes are zero-based; XLSX uses A1 ranges; CSV coordinates are one-based. PostgreSQL migrations persist identity, membership, document/version metadata, grants, and audit. Financial tables arrive with their owning workflows.

## Exit gates

See the [final hardening review and traceability](M0-FINAL-REVIEW.md).

Pass `make check` and the PostgreSQL integration gate from a clean checkout. Verify permissions, revocation, migration replay, private storage, and independently authored synthetic gold. See [local runbook](M0-RUNBOOK.md). Before parser tuning, verify usage rights for 20 development and 10 holdout reports, with at least five unseen companies in holdout. Keep variants of a report in the same split. M5 freezes the pipeline, annotations, and scoring configuration before running scored holdout evaluation.
