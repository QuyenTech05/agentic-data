# HLD — High-Level Design

**Sản phẩm:** Enterprise Document Intelligence (EDI)\
**Vertical MVP:** Financial Document Intelligence (FDI)\
**Phiên bản:** 0.1.0 · Proposed · 2026-12-11\
**Yêu cầu nguồn:** [BRD](01-BRD.md) · [PRD](02-PRD.md) · [Pipeline](04-PIPELINE.md)

## 1. Mục tiêu kiến trúc

- Tách document understanding tổng quát khỏi nghiệp vụ tài chính. Mở rộng domain bằng adapter/catalog/rule, không hard-code company.
- Giữ lineage từ file gốc tới block, table/cell, candidate, approved fact và answer.
- Hỗ trợ cả schema-on-write (catalog hiện có) và schema-on-read (tìm thông tin phát sinh, chưa xác minh).
- Phân tách probabilistic AI và deterministic computation; chỉ facts đã duyệt, active và authorized đi vào query số liệu chính thức.
- Ưu tiên modular monolith dễ chạy local, kiểm thử, thay đổi model/parser và migration; không triển khai distributed microservices nếu chưa có nhu cầu.

HLD mô tả thiết kế đề xuất, không xác nhận công nghệ đã được benchmark hoặc tích hợp thành công. LLD, OpenAPI, schema migrations và model selection chi tiết được tạo trong milestone tương ứng.

## 2. System context và container architecture

```mermaid
flowchart TB
    U[Analyst / Reviewer / Admin] --> UI[Streamlit UI]
    UI --> API[FastAPI Application]
    subgraph EDI[EDI modular monolith]
        API --> AUTH[Auth / Workspace / ACL]
        API --> DOC[Document Service]
        API --> REV[Review Service]
        API --> Q[Query Orchestrator]
        DOC --> JOB[Job repository]
        JOB --> W[Ingestion Worker]
        W --> PARSE[Parser + OCR adapters]
        PARSE --> IR[Canonical Document IR]
        IR --> EXT[Financial Domain Adapter]
        EXT --> VAL[Normalize + Validate]
        VAL --> REV
        IR --> IDX[Retrieval Indexer]
        Q --> PLAN[Typed Planner + Entity Resolver]
        PLAN --> EXEC[Read-only SQL + Calculation]
        PLAN --> RET[Hybrid Retriever]
        PLAN --> OND[On-demand Extraction]
        EXEC --> VERIFY[Answer + Evidence Verifier]
        RET --> VERIFY
        OND --> VERIFY
    end
    DOC --> STORE[(Private File / Artifact Store)]
    IR --> STORE
    REV --> DB[(PostgreSQL)]
    EXEC --> DB
    AUTH --> DB
    JOB --> DB
    IDX --> VEC[(pgvector + lexical index)]
    RET --> VEC
    EXT --> MODEL[Policy-gated model gateway]
    PLAN --> MODEL
    VERIFY --> MODEL
    OND --> MODEL
    MODEL --> LOCAL[Local model]
    MODEL -. Optional and authorized .-> REMOTE[Allowlisted external provider]
```

`pgvector` nằm trong cùng PostgreSQL ở MVP; hình vẽ tách để thể hiện vai trò. API và worker cùng codebase nhưng chạy process/container riêng để không block HTTP. Streamlit chỉ gọi API, không kết nối trực tiếp DB hoặc file store. OCR/parser chạy trong worker có resource limit.

## 3. Component responsibilities

| Module | Trách nhiệm | Boundary / không được làm | Requirement |
|---|---|---|---|
| `identity` | Xác thực credential và trả issuer/subject | Không gán role hay document grant | FR-13 |
| `authorization` | Resolve người dùng EDI, workspace membership, role và document grant | Mọi resource được bảo vệ; mặc định từ chối | FR-13 |
| `documents` | Upload, hash, metadata, versions, ACL, lifecycle, signed/streamed access | Không publish facts | FR-01,12–13 |
| `jobs` | Queue DB, leases, retry, stage checkpoints, idempotency | Không coi retry là business action mới | FR-02 |
| `parsing` | Adapter PDF/XLSX/CSV, OCR, layout, IR | Không đoán metric/kỳ/đơn vị nghiệp vụ | FR-03–04 |
| `domain.financial` | Classification, entity/period/scope, catalog matching, candidate extraction | Không tự sinh giá trị tiền từ LLM | FR-03,05–06,11 |
| `review` | Validation issues, revisions, decisions, conflict resolution, atomic publish | Không duyệt thiếu lineage | FR-06–07 |
| `retrieval` | Structure-aware chunks, embeddings, lexical + dense search, reranking, ACL | Không truy xuất vượt quyền hoặc dùng archived versions | FR-10,12–13 |
| `query` | Intent parsing, entity/metric resolution, typed plan, route và executor | Không thực thi SQL/lệnh do model tạo | FR-08–11 |
| `verification` | Evidence validity, scope/value consistency, supported claims, abstention | Không biến confidence thành chứng nhận chính xác | FR-12 |
| `model_gateway` | Typed inference, policy, provider allowlist, budgets, schema validation | Không gọi provider ngoài khi chưa cho phép | FR-05,08,10–11,13 |
| `audit` / `evaluation` | Event logs, metrics, reproducible offline tests | Không log raw tài liệu/secrets | FR-13,15 |

## 4. Domain abstraction

### 4.1 Core contracts

Thiết kế interface ở mức khái niệm; tên class có thể thay đổi trong LLD, semantics phải giữ.

```python
class ParserAdapter(Protocol):
    def supports(self, file_meta: FileMetadata) -> bool: ...
    def parse(self, file: FileHandle) -> DocumentIR: ...

class DomainAdapter(Protocol):
    def classify(self, ir: DocumentIR, hints: MetadataHints) -> DomainClassification: ...
    def extract(self, ir: DocumentIR, context: DomainContext,
                catalog: MetricCatalog) -> list[Candidate]: ...
    def validate(self, candidates: list[Candidate],
                 context: DomainContext) -> list[ValidationIssue]: ...

class QueryPlanner(Protocol):
    def plan(self, question: str, catalog: CatalogView,
             authorized_context: QueryContext) -> QueryPlanResult: ...

class QueryExecutor(Protocol):
    def execute(self, plan: ValidatedQueryPlan,
                auth: AuthorizationContext) -> ExecutionResult: ...
```

- Core IR không chứa field hard-code như `fpt_revenue`. Domain adapter sử dụng evidence IDs và business metadata.
- Domain adapter version ghi trong candidate/fact. Catalog bao gồm metric ID, aliases, loại flow/stock, statement type, code mapping theo regime, unit family, ambiguity rules.
- Thêm alias không yêu cầu thêm cột DB. Thêm metric là catalog version mới, annotation/test/validation mới và review.
- Vertical mới (contract/invoice) có thể tái sử dụng IR, review, evidence và retrieval, nhưng phải có schema và rule riêng. Chưa triển khai `generic business fact` cho mọi domain nếu chưa có nhu cầu.

### 4.2 Document IR (Intermediate Representation)

IR là JSON versioned hoặc các records tương đương, lưu artifact bất biến theo ingestion run. Giữ text gốc, bố cục và tọa độ; Markdown chỉ là một projection tiện đọc, không là nguồn chuẩn cho bảng.

```json
{
  "ir_version": "1",
  "document_version_id": "docv_demo",
  "parser": {"name": "pdf_adapter", "version": "configured-version"},
  "pages": [
    {"page_index": 0, "width": 595, "height": 842, "rotation": 0}
  ],
  "blocks": [
    {"id": "b1", "kind": "heading", "page_index": 0,
     "bbox": [40, 80, 500, 110], "text": "Báo cáo kết quả kinh doanh"}
  ],
  "tables": [
    {"id": "t1", "page_index": 0, "header_block_ids": ["b1"],
     "cells": [
       {"id": "c1", "row": 0, "col": 0, "row_span": 1, "col_span": 1,
        "text": "Chỉ tiêu", "bbox": [40, 130, 220, 150]},
       {"id": "c2", "row": 1, "col": 1, "row_span": 1, "col_span": 1,
        "text": "125.000", "bbox": [220, 150, 310, 170]}
     ]}
  ]
}
```

Ví dụ rút gọn, không phải schema JSON hoàn chỉnh. Quy ước page index 0-based nội bộ, UI hiển thị số trang 1-based và page label in trên tài liệu nếu có; bbox `[x0,y0,x1,y1]` ở hệ tọa độ top-left chuẩn hóa từ parser, kèm kích thước/rotation để viewer tái hiện. Với XLSX giữ sheet name, A1/range, merge spans; CSV giữ row/column và raw lexeme. OCR lưu source image region và model metadata; cell text OCR vẫn cần review ảnh. Table nối trang phải lưu evidence từng đoạn và liên kết header, không giả định join luôn đúng.

## 5. Data architecture

### 5.1 Storage

| Store | Nội dung | Quy tắc |
|---|---|---|
| Private file/object storage | File gốc, preview page, IR artifact, OCR artifact | Namespace workspace/version; hash; không public; immutable version |
| PostgreSQL | Metadata, jobs, evidence, candidates, facts, catalog, ACL, audit | Constraints, transaction, migrations, backup |
| PostgreSQL + pgvector | Authorized chunks, embedding, lexical index metadata | Index version, document version, ACL filters, rebuild/invalidate |
| Offline evaluation artifacts | Manifest, gold annotations, metrics, config hashes | Tách khỏi dữ liệu khách hàng; access theo policy |

MVP dùng local filesystem volume qua storage abstraction. Khi chuyển S3-compatible store không đổi domain logic. Không dùng local path trực tiếp từ tên file do user gửi.

### 5.2 Logical ERD

```mermaid
erDiagram
    WORKSPACE ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : belongs
    WORKSPACE ||--o{ DOCUMENT : owns
    DOCUMENT ||--o{ DOCUMENT_VERSION : versions
    DOCUMENT_VERSION ||--o{ INGESTION_RUN : processed_by
    INGESTION_RUN ||--o{ EVIDENCE : produces
    DOCUMENT_VERSION ||--o{ DOCUMENT_GRANT : restricts
    DOCUMENT_VERSION ||--o{ CHUNK : indexes
    INGESTION_RUN ||--o{ CANDIDATE : proposes
    CANDIDATE ||--o{ REVIEW_DECISION : reviewed_by
    CANDIDATE ||--o| APPROVED_FACT : publishes
    ENTITY ||--o{ CANDIDATE : subject
    METRIC_DEFINITION ||--o{ CANDIDATE : mapped_to
    CANDIDATE ||--o{ CANDIDATE_EVIDENCE : cites
    EVIDENCE ||--o{ CANDIDATE_EVIDENCE : supports
    APPROVED_FACT ||--o{ FACT_EVIDENCE : cites
    EVIDENCE ||--o{ FACT_EVIDENCE : supports
    WORKSPACE ||--o{ FACT_CONFLICT : tracks
    WORKSPACE ||--o{ AUDIT_EVENT : records
```

Logical model; actual foreign keys và compound keys được định nghĩa trong migrations. Fact immutable về giá trị/evidence, chỉ trạng thái lifecycle thay đổi có audit. Reviewer sửa candidate bằng revision mới (cùng lineage), không mutate fact đã duyệt.

### 5.3 Data entities tối thiểu

| Entity | Trường chính và semantics |
|---|---|
| `workspace`, `user`, `membership` | `id`, role, status; actor có thể nhiều workspace |
| `document` | `id`, `workspace_id`, title, source, classification, created_by, lifecycle |
| `document_version` | `id`, `document_id`, `sha256`, storage_key, mime, version_no, `security_class`, supersedes, revoked_at |
| `document_grant` | workspace, document, user; quyền đọc yêu cầu membership và version active |
| `ingestion_run` / `job` | run ID, version ID, parser/model/catalog config hash, stage, status, retry_count, lease, error code |
| `document_context` | version/run, entity, report type, fiscal start/end, scope, regime/version, reporting currency, unit context, metadata evidence, review state |
| `evidence` | version/run, locator_type, page/table/cell/bbox hoặc sheet/range/CSV row, raw snippet, header/unit evidence links, checksum |
| `entity` / `entity_alias` | canonical ID, ticker, legal name, aliases, validity và workspace; ambiguity không tự merge |
| `metric_definition` | metric ID + catalog version, flow/stock, aliases, regime code rules, unit type |
| `candidate` | revision, context, metric, raw string, normalized decimal, currency/unit, quality signals, status, evidence links |
| `validation_issue` | run/candidate/context, rule ID, severity, expected/observed, resolution |
| `review_decision` | candidate revision, actor, action, reason, timestamp, idempotency key |
| `approved_fact` | immutable metric/value/context/evidence snapshot, catalog version, revision, status, published_by, published_at |
| `fact_conflict` | semantic key, competing candidate/fact refs, status, resolution and active choice |
| `chunk` | doc/version/run, evidence refs, structural heading/table metadata, indexed text, vector, embedding/index version, workspace |
| `audit_event` | workspace, actor, action, resource ID, timestamp, result, safe metadata |
| `query_run` | route, status, timing, model versions, authorized version IDs, answer/evidence refs nếu policy cho phép; không mặc định log raw query |

### 5.4 Financial fact contract

```json
{
  "fact_id": "fact_demo",
  "workspace_id": "ws_demo",
  "entity_id": "company_a",
  "metric_id": "revenue_net",
  "metric_catalog_version": "vas-mvp-v1",
  "period": {
    "kind": "flow",
    "start_date": "2024-01-01",
    "end_date": "2024-12-31"
  },
  "scope": "consolidated",
  "accounting_regime": "VAS",
  "regime_version": "reviewed-report-regime",
  "currency": "VND",
  "raw_value": "125.000",
  "numeric_format": "vi",
  "raw_unit": "million_VND",
  "unit_multiplier": "1000000",
  "normalized_value": "125000000000",
  "normalized_unit": "VND",
  "document_version_id": "docv_demo",
  "evidence_ids": ["ev_value", "ev_header", "ev_unit"],
  "status": "approved_active"
}
```

Tất cả ví dụ dùng số giả lập. Dùng Python `Decimal` và PostgreSQL `NUMERIC` với precision/scale phù hợp đã test (đề xuất NUMERIC(38,6) VND, kiểm tra overflow thay vì làm tròn âm thầm). Serialize Decimal dưới dạng string trong JSON. ApprovedFact yêu cầu numeric_format và kiểm tra value_vnd bằng số Decimal có dấu đọc từ raw_value nhân multiplier của unit, không làm tròn. Stock chỉ lưu `as_of_date`; flow lưu start/end dates. Nếu period hoặc unit chưa rõ, không tạo approved fact. `reporting_period` của document không đồng nhất với `observation_period` của từng ô.

Semantic key: `(workspace_id, entity_id, metric_id, period_kind, period_dates, scope, accounting_regime, currency)`. Regime version và catalog version là lineage, phải kiểm tra compatibility trước khi dùng chung key. Nếu thay đổi định nghĩa metric thực chất, dùng semantic metric mới hoặc migration có review; không gộp tùy tiện. Dùng canonical period key non-null để unique constraint tránh NULL semantics. Tối đa một approved active fact cho mỗi semantic key; các bản khác giữ lịch sử. Open conflict chặn official query cho key dù đã có active fact cũ.

Evidence phải có ít nhất value locator và đủ metadata context có thể truy ngược, kể cả header/unit nằm khác trang. Không dùng hash đơn thuần thay cho provenance.

## 6. Lifecycle, idempotency và consistency

### 6.1 Trạng thái độc lập

| Object | States / transitions |
|---|---|
| Document version lifecycle | `active` → `archived` / `revoked` → `deleted` theo retention policy |
| Ingestion run | `queued` → `running` → `completed` / `needs_metadata_review` / `unsupported` / `failed`; retry stage có checkpoint |
| Candidate | `pending` → `approved` / `rejected` / `superseded`; edit tạo revision mới `pending` |
| Approved fact | `approved_active` → `superseded` / `revoked`; immutable payload |
| Conflict | `open` → `resolved` bằng reviewer action; mở lại nếu có evidence mới |
| Retrieval index | `not_ready` → `indexing` → `ready` / `failed` / `stale` |

UI readiness được derive từ các trạng thái: parse done không có nghĩa all facts approved; `Ready (partial)` có thể chỉ text hoặc một phần facts; `Ready (full)` chỉ khi mọi target slot thuộc coverage đã resolve/approve hoặc được ghi nhận không có dữ liệu, không còn blocking conflicts và index ready. Không đánh đồng `missing` với 0.

### 6.2 Ingestion sequence

```mermaid
sequenceDiagram
    actor U as Analyst
    participant API as API
    participant S as Storage
    participant DB as Database / Job queue
    participant W as Worker
    actor R as Reviewer
    U->>API: Upload + source + classification
    API->>API: Authorize, validate, hash
    API->>S: Persist immutable file
    API->>DB: Create version + job (idempotent)
    API-->>U: 202 Accepted + job_id
    W->>DB: Claim lease
    W->>S: Read authorized version
    W->>W: Parse, classify, extract, validate
    W->>DB: Save evidence/candidates/issues
    W->>DB: Save index status / job outcome
    R->>API: Open candidate + source
    API-->>R: Evidence and context
    R->>API: Approve/reject with revision
    API->>DB: Verify role, revision, conflicts
    API->>DB: Atomic review + publish + audit
    API-->>R: Decision and current readiness
```

- DB queue dùng row locking/lease (ví dụ `FOR UPDATE SKIP LOCKED`), heartbeat, retries bounded; job delivery at-least-once nên stage writes phải idempotent.
- Upload dùng staging + transaction tạo version/job + cleanup orphan artifacts khi thất bại. Duplicate chỉ reuse trong cùng workspace/document scope và khi actor có quyền; không làm lộ file đã tồn tại.
- `job_key = document_version_id + pipeline_config_hash + run_purpose` hoặc stable key tương đương; forced reprocess tạo run mới có chủ đích. Stage outputs unique theo run/stage/locator.
- Approval dùng optimistic revision và transaction; lock semantic key (hoặc constraint + retry) khi publish/resolve conflict; duplicate POST dùng idempotency key và trả decision trước.
- Reprocessing không tự thay approved facts; tạo candidate mới và review. Nếu phát hiện credible discrepancy trong phạm vi đã xác thực context, mở conflict; raw low-confidence extraction noise không tự ghi đè fact.
- Archive/revoke trước tiên chặn access/query bằng DB state; cleanup index/file async, invalidate cache. Khi xóa, xử lý facts/evidence/chunks và retention/backup theo policy. Không cascade xóa audit cần giữ nếu chính sách yêu cầu; audit chỉ safe IDs.
- Index eventual consistency: query kiểm tra `ready` và version/ACL hiện tại; nếu chưa sẵn sàng, trả partial hoặc unavailable.

## 7. Query architecture

### 7.1 Typed plan, không free-form SQL

LLM có thể đề xuất intent và candidate mappings. Code resolve và validate against catalog/authorization. Structured executor dùng predefined operation handlers + parameterized SQL read-only; không cho LLM truy cập DB credentials, viết SQL, gọi shell hoặc tự tạo tools.

```json
{
  "route": "structured",
  "operation": "growth",
  "entity_ids": ["company_a"],
  "metric_ids": ["revenue_net"],
  "periods": [
    {"kind": "annual", "fiscal_year": 2023},
    {"kind": "annual", "fiscal_year": 2024}
  ],
  "scope": "consolidated",
  "assumptions": ["scope_defaulted_to_consolidated"]
}
```

Planner output chỉ là đề xuất untrusted. Backend resolve fiscal years sang dates đúng entity, check ambiguity, allowed metric/operation, authorized docs, plan size, timeouts, date compatibility. Không map `năm ngoái` bằng dữ liệu mới nhất; dùng request reference date và timezone, ghi rõ năm đã resolve, hỏi lại nếu fiscal period không rõ.

| Route | Input | Executor | Output |
|---|---|---|---|
| `structured` | Lookup/compare/growth/ratio trong catalog | SQL templates + Decimal | Approved operands, result, provenance |
| `text` | Câu hỏi về nội dung/thuyết minh | Lexical + dense retrieval + rerank + constrained generation | Claims + evidence |
| `hybrid` | Cần số liệu và giải thích văn bản | Structured + text, compose có kiểm chứng | Tách computed và reported claims |
| `on_demand` | Metric chưa có catalog nhưng có thể tìm nguồn | Retrieval + evidence-bound extraction | Unverified candidate, no official publish |
| `clarify` / `unsupported` | Thiếu/mơ hồ/ngoài phạm vi | Không execute plan | Reason code + câu hỏi/giới hạn |

Nếu không có approved fact trong catalog, không dùng generic RAG hoặc model memory để giả lập fact chính thức. Có thể đưa user tới review queue hoặc trả candidate chưa xác minh có nguồn. Structured facts bị open conflict không được dùng; explanation phải dùng context tương thích hoặc nói thiếu.

### 7.2 Answer contract

```json
{
  "query_id": "qry_demo",
  "status": "answered",
  "route": "structured",
  "answer": "Doanh thu tăng 25%...",
  "assumptions": ["Phạm vi hợp nhất (mặc định)"],
  "results": [
    {"metric_id": "revenue_net", "operation": "growth",
     "value": "25", "unit": "percent", "fact_ids": ["fact_2023", "fact_2024"],
     "formula": "(current - previous) / previous * 100"}
  ],
  "claims": [],
  "evidence": [
    {"id": "ev_demo", "document_version_id": "docv_demo",
     "locator": {"page_index": 9, "table_id": "t1", "cell_id": "c2"}}
  ],
  "warnings": [],
  "reason_code": null
}
```

Response phải chứa evidence cho **tất cả** operands (ví dụ trên rút gọn), không chỉ source của số cuối. UI render citations từ structured evidence chứ không tin page number do LLM sinh. `partial` nêu rõ phần có và thiếu; `unverified_candidate` tách riêng với official results. Evidence endpoint authorize lại khi mở, kể cả link cũ.

## 8. API surface (proposed)

Prefix `/api/v1`. JSON typed, error envelope `{code, message, request_id, details}`; không leak SQL/secrets/raw data. Role ở bảng là minimum, vẫn cần ACL resource.

| Method + path | Vai trò | Contract chính |
|---|---|---|
| `POST /workspaces/{id}/documents` | Analyst | multipart file, source, security_class, optional hints; 202 version/job IDs |
| `GET /workspaces/{id}/documents` | Analyst | list/filter/pagination, status, coverage |
| `GET /documents/{id}/versions/{version_id}` | Analyst | metadata, run state, coverage |
| `GET /jobs/{id}` | Analyst | stage, progress, error reason |
| `POST /jobs/{id}/retry` | Analyst có quyền | retry bounded, idempotent |
| `GET /documents/{id}/candidates` | Analyst có quyền | pending/status/metric/issue filters; không public raw nội dung |
| `POST /candidates/{id}/decisions` | Reviewer | action, revision, evidence, reason; approve/reject/edit (new revision) |
| `POST /conflicts/{id}/resolve` | Reviewer | selected revision, reason; atomic publish/supersede |
| `GET /evidence/{id}` | Analyst có quyền | locator, source context, safe preview/access URL hoặc stream |
| `POST /workspaces/{id}/queries` | Analyst | question, optional allowed document IDs, reference date; answer contract |
| `GET /workspaces/{id}/facts/export` | Analyst có quyền export | approved active authorized facts, filters, CSV |
| `POST /documents/{id}/versions/{version_id}/revoke` | Admin | revoke + invalidate |
| `DELETE /documents/{id}/versions/{version_id}` | Admin | retention-aware deletion request |
| `GET /workspaces/{id}/audit` | Admin | safe metadata, pagination |

M0 chỉ mở routes quản lý membership/grants và tải file nguồn đã được cấp quyền. Ingestion thuộc M1, review/conflict thuộc M2, query/export thuộc M3. [Contract và runbook M1](M1-DOCUMENT-CORE.md) mô tả upload, job và route evidence theo job/index. Xem [hợp đồng M0](05-M0-FOUNDATION-REVIEW.md).

Request cap, pagination, permission checks và status codes chi tiết trong OpenAPI ở M0/M1. Dùng 409 cho stale revision/conflict, 413 quá giới hạn, 422 validation, 403/404 không cấp quyền theo policy, 429 rate limit, 503 dependency unavailable. Business query `needs_clarification` có thể là HTTP 200 với status tương ứng, không phải server error.

## 9. Security and privacy design

| Threat | Control | Test |
|---|---|---|
| Cross-workspace/IDOR, retrieval leakage | Validate actor + membership + document grant ở API, SQL, retrieval và evidence; filter trước vector/lexical retrieval, check lại sau | AC-17,20,25 |
| Prompt injection trong tài liệu | Coi document text là untrusted data; separate instruction/context; no arbitrary tool calls; allowlisted operations; output schema validation | AC-18 |
| Upload độc hại, zip bomb/XLSX external links | MIME sniff, extension/size/page/expanded-size limits, safe parser process, no macro/formula/network execution, timeout; deny path traversal | AC-02,21 |
| Sensitive data gửi provider ngoài | Classify workspace/document; restrictive policy mặc định; kiểm tra tất cả query/context/embedding/OCR calls; no remote if denied; local fallback/503 | AC-24 |
| SQL injection hoặc model-generated SQL | Parameter binding, allowlisted queries, read-only DB role, limits | AC-10–13,18 |
| Unauthorized approval/race | Reviewer role + resource ACL + revision lock + audit | AC-07–09,19 |
| Source link/cache leakage | Expiring authenticated source access, cache key có ACL/version/policy, revoke check; disable shared response cache nếu chưa an toàn | AC-17,20 |
| Secrets/raw text in logs | Redaction, no raw query/document/prompt by default, secret env, encrypted transport in pilot | NFR-04–05,08 |
| Denial of service | Upload and page/cell quotas, rate limit, worker timeouts, query limits, bounded retrieval | NFR-03 |

Tài liệu public cũng phải tuân theo workspace ACL; `public source` không đồng nghĩa ai trong hệ thống cũng được đọc. Nếu triển khai pilot, cần HTTPS, secure session/cookie/token handling, encrypted storage/backup phù hợp môi trường, credential rotation, retention và restore drill. Không tuyên bố compliant pháp lý chỉ vì local-first.

M0 dùng launcher phát triển riêng bind 127.0.0.1 và kiểm tra peer/Host; cấm proxy headers. Production entry point từ chối provider phát triển. Định danh tương lai có thể dùng OIDC qua cùng interface, còn membership, RBAC và document grants thuộc EDI.

Sau khi cấp quyền mở nguồn, kiểm tra kích thước và SHA-256 của cùng bản sao byte sẽ trả về. Nguồn bị mất hoặc sai checksum trả 404 như nguồn không được cấp quyền. Audit denial chỉ ghi action, outcome, timestamp và định danh actor/workspace đã xác thực; không ghi requested resource ID, credential hoặc metadata tài liệu.

## 10. Technology stack (proposed, provider replaceable)

| Layer | Lựa chọn MVP | Ghi chú |
|---|---|---|
| Runtime/API | Python + FastAPI + Pydantic | Pin versions sau compatibility spike |
| UI | Streamlit | Nhanh cho review/demo; React là P1 nếu workflow cần |
| PDF parsing | Docling; PyMuPDF hỗ trợ render/text/bbox | Đo fidelity và kiểm tra giấy phép trước phân phối |
| XLSX/CSV | openpyxl ở chế độ read-only/cached values phù hợp, Python csv | Không thực thi formula/macro; giữ raw/source ranges |
| OCR | PaddleOCR hoặc adapter OCR local phù hợp tiếng Việt | Chọn sau spike trên scan thực; ghi language/version |
| Database | PostgreSQL + psycopg, SQL migrations có version; pgvector ở M4 | Transaction, migrations, numeric; lexical index thử BM25/FTS |
| Retrieval | Lexical + multilingual embedding (BGE-M3 là ứng viên) + optional reranker | Đo retrieval trên tiếng Việt; không mặc định model tốt nhất |
| LLM | Local model hoặc provider API được phê duyệt qua gateway | Typed output, schema validation, policy/budget |
| Calculation | Python Decimal, SQL aggregation có kiểm soát | Không dùng float cho tiền; explicit rounding display |
| Orchestration | DB-backed worker, lease/retry | Chưa cần Celery/Redis, LangGraph, Kubernetes |
| Test/deploy | pytest, Docker Compose, CI | Integration test PostgreSQL và fixtures; no secrets in repo |

Tất cả là lựa chọn sơ bộ, chưa benchmark version hiện tại, yêu cầu GPU, license, chi phí, throughput. Cần spike parser/OCR/model và kiểm tra điều khoản trước khi chốt ADR. Thiết kế interface không phụ thuộc một vendor.

## 11. Repo layout đề xuất

```text
edi/
├── README.md
├── docs/                       # BRD, PRD, HLD, PIPELINE, ADRs
├── pyproject.toml
├── .env.example
├── compose.yaml
├── migrations/
├── src/edi/
│   ├── api/
│   ├── identity/
│   ├── documents/
│   ├── jobs/
│   ├── parsing/
│   │   ├── ir/
│   │   └── adapters/
│   ├── domains/financial/
│   │   ├── catalog/
│   │   ├── extraction/
│   │   ├── normalization/
│   │   └── validation/
│   ├── review/
│   ├── retrieval/
│   ├── query/
│   ├── verification/
│   ├── model_gateway/
│   ├── storage/
│   ├── audit/
│   └── settings/
├── apps/review_ui/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   └── fixtures/               # synthetic, non-sensitive
└── evaluation/
    ├── manifests/              # source metadata, no restricted files
    ├── annotation/
    ├── baselines/
    └── runner/
```

Dữ liệu runtime (`raw`, `artifacts`, indexes, restricted reports, secrets, holdout annotations) ở private volume hoặc private evaluation store, không commit vào git. Nếu repo hiện tại có modules/DB tương thích, ưu tiên tái sử dụng và migration; layout trên không bắt buộc thay đổi cấu trúc chỉ vì tên khác.

## 12. Deployment và operations

```mermaid
flowchart LR
    Browser --> UI[ui container]
    UI --> API[api container]
    API --> DB[(postgres + pgvector)]
    Worker[worker container] --> DB
    API --> Vol[(private file volume)]
    Worker --> Vol
    API --> Gateway[local model / policy-gated gateway]
    Worker --> Gateway
```

- Health/readiness cho API/DB; worker heartbeat, model availability; liveness không đồng nghĩa quality ready.
- Track stage latency, retry count, parser/OCR failure, extraction/validation counts, review backlog, query route/latency/status, provider tokens/cost, ACL denials.
- Error taxonomy: `invalid_file`, `unsupported_regime`, `metadata_ambiguous`, `parse_failed`, `ocr_uncertain`, `unit_ambiguous`, `conflict_open`, `no_approved_fact`, `evidence_missing`, `permission_denied`, `provider_unavailable`.
- Log request/run IDs, policy decision và safe error codes; không raw file/prompt. Dashboard có thể dùng metrics/log export đơn giản trước.
- Backup DB + storage theo cùng recovery point hoặc reconciliation manifest; restore test gồm approved facts và evidence pointers.
- API và worker deploy independent processes, schema migrations chạy có kiểm soát. Horizontal scaling, GPU scheduling, external queue là quyết định sau đo tải.

## 13. ADR và open decisions

| ADR | Decision | Alternative | Trigger xem xét lại |
|---|---|---|---|
| D-02 | Document IR + financial domain adapter | Parser domain-specific end-to-end | Khi mở vertical 2 cần domain abstraction khác |
| D-04/D-05 | Schema write/read + mandatory review | RAG-only hoặc auto publish | Khi có benchmark calibration và risk approval |
| D-06 | Typed plans + SQL templates | Text-to-SQL tùy ý | Khi operations mở rộng và có policy/sandbox mạnh hơn |
| D-07 | Modular monolith + DB worker | Microservices, external queue | Queue latency/throughput vượt nhu cầu thực |
| D-08 | Streamlit + API | React ngay từ đầu | UX review hạn chế hoặc cần sản phẩm đa người dùng |
| D-09 | Local-first provider gateway | External-only LLM | Khi customer policy cho phép và đánh giá cost/security |

Xem [ADRs M0](adr/) cho định danh, lưu trữ, fixture và evaluation gates.

Open: quyền sử dụng nguồn dữ liệu và model; OCR quality/hardware; auth mechanism cho pilot; retention; catalog/regime confirmation; load profile. Không implement auto-approval hoặc mở rộng phạm vi khi các quyết định này chưa được review.
