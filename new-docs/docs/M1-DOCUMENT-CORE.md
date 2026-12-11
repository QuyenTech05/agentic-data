# M1 Document Core

M1 extends the local EDI foundation. An authorized upload creates an immutable source version and one parser job. The worker reads the source only after its size and SHA-256 pass verification. It then stores a versioned Document IR and evidence locators. The API and local evidence UI recheck the document grant and active version on each read.

## Run locally

Use the database and credentials from the [M0 runbook](M0-RUNBOOK.md), then run the migrations again. Start the API and worker in separate terminals with the EDI environment loaded.

```sh
python -m app.edi.database
python -m app.edi.dev serve
python -m app.edi.ingestion
```

Use the development bearer credential and workspace ID created by the local operator. Here is an upload using the synthetic CSV.

```sh
curl -fsS -H "Authorization: Bearer ${EDI_DEV_TOKEN}" \
  -F "file=@data/synthetic/edi/lantern.csv" \
  -F 'source=independently authored synthetic fixture' \
  -F 'security_class=restricted' \
  "http://127.0.0.1:8000/api/v1/workspaces/${EDI_WORKSPACE_ID}/documents"
```

Use the returned job ID with `GET /api/v1/jobs/{job}`. The response has status, reason, parser attempts, warnings, metadata observations, and evidence count. Evidence uses `GET /api/v1/jobs/{job}/evidence/{index}` with a zero-based index. The original uses the M0 version source route. For a local viewer, run:

```sh
python -m streamlit run app/edi/evidence_ui.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

## Contracts and test coverage

| Requirement | Implementation and verification |
|---|---|
| FR-01/02, AC-01/02/19 | Multipart upload accepts CSV, XLSX, or PDF with explicit source and classification. It enforces a 50 MiB file limit, a bounded multipart envelope and 30-second receive timeout. Authorized repeat uploads of the same bytes, format, and classification reuse the existing version and job. PostgreSQL lease tokens fence stale workers. A parser timeout or expired lease is retried up to three attempts. The upload, failure, replay, and lease integration cases run against PostgreSQL. |
| FR-03/04, AC-03/21/22 | The adapters preserve CSV row/column positions, XLSX sheet and A1 positions, and PDF blocks and detected table cells with page and bounding box. Evidence and observation tests use synthetic comparative headers, a PDF table, two XLSX sheets, and a formula cell. XLSX formulas remain literal evidence with a warning. Archives with macro content or external workbook links are rejected. |
| BR-07/13, FR-12/13, AC-17/20 | Evidence reads resolve through the current document grant and active version. The integration test covers denial across workspaces and denial after revocation. |

M1 stores evidence in PostgreSQL JSONB for this local implementation. A parser subprocess has a 30-second wall-clock limit, CPU and address-space limits, and a 16 MiB artifact limit. Stable reason codes distinguish malformed, unsupported, and unverifiable sources. The job API accepts an explicit retry for a failed parser process within the attempt limit. Malformed or unsupported inputs require a corrected source. Timeouts and expired leases receive bounded automatic retries.

Evidence is returned only while its original still matches the recorded size and SHA-256. The local viewer supports upload, job status, and evidence inspection.

Metadata observations point to visible year, scope, and currency or unit labels. They require review and do not establish the legal entity, reporting dates, accounting regime, or a normalized financial amount. The PDF adapter flags pages with no usable text. OCR is deferred, and detection of image-only tables on mixed pages is incomplete. The XLSX adapter preserves raw values and grid coordinates. Merged range geometry and styles are outside this slice. CSV support is limited to rectangular UTF-8 files with a header. Full AC-04 normalization remains with M2. The rights-verified manifest and company-disjoint holdout remain prerequisites to parser tuning.
