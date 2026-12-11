# PRD — Product Requirements Document

**Sản phẩm:** Enterprise Document Intelligence (EDI)\
**Vertical MVP:** Financial Document Intelligence (FDI)\
**Phiên bản:** 0.1.0 · Draft for review · 2026-12-11\
**Nguồn yêu cầu:** [BRD](01-BRD.md) · [HLD](03-HLD.md) · [Pipeline](04-PIPELINE.md)

## 1. Product vision

> Upload báo cáo tài chính tiếng Việt từ nhiều doanh nghiệp, không cần chuyển thủ công sang một mẫu Excel duy nhất. Hệ thống đọc, đề xuất và kiểm tra số liệu; người dùng hỏi bằng ngôn ngữ tự nhiên và nhận được câu trả lời có bằng chứng hoặc lý do không thể trả lời.

Sản phẩm dài hạn là nền tảng Document Intelligence có các domain adapter. Sản phẩm MVP là workflow tài chính hoàn chỉnh, từ upload tới verified answer, chứ không phải bộ công cụ chung có nhiều tính năng chưa dùng được.

**North star:** số lượng câu hỏi nghiệp vụ được giải quyết đúng, có nguồn kiểm tra được và không cần người dùng tìm lại tài liệu thủ công.

## 2. Persona và jobs-to-be-done

| Persona | Job story | Kết quả cần đạt |
|---|---|---|
| Analyst | Khi nhận báo cáo mới, tôi muốn hệ thống đọc và chuẩn hóa số liệu mà không viết parser theo mã công ty | Có candidate + evidence, biết nội dung nào chưa đọc được |
| Reviewer | Khi số liệu được đề xuất, tôi muốn xem đúng ô nguồn, scope, kỳ, đơn vị và lỗi validation | Duyệt có căn cứ; không mất dấu thao tác |
| Analyst | Khi phân tích nhiều doanh nghiệp, tôi muốn hỏi tự nhiên, so sánh và tính tăng trưởng | Kết quả đúng, không nhầm context, có công thức và nguồn |
| Analyst | Khi hỏi nguyên nhân biến động, tôi muốn tìm phần giải thích trong thuyết minh | Tóm tắt có trích dẫn, không bịa nguyên nhân |
| Admin | Khi thêm người dùng/tài liệu, tôi muốn giới hạn quyền, truy vết và kiểm soát model provider | Không rò rỉ dữ liệu hoặc quyền |

## 3. Scope và ưu tiên

**P0:** bắt buộc để nghiệm thu MVP. **P1:** có thể triển khai sau P0, không phải điều kiện release. **P2:** roadmap.

| Nhóm | P0 — MVP | P1/P2 |
|---|---|---|
| Ingestion | PDF text, XLSX dạng bảng, CSV tương thích; scan OCR best-effort có review, rõ hạn chế | Word/email, file batch lớn, connector |
| Understanding | Classifier, layout/table, metadata, 5 metric, catalog versioned | Layout model fine-tuning, regime mới, schema editor |
| Review | Candidate queue, evidence viewer, sửa/từ chối/duyệt, conflict resolution | Auto-approval có calibrated precision, dual review |
| QA | Lookup, compare, growth, 2 ratios, text RAG, hybrid explanation, on-demand candidate có nguồn | Multi-turn complex planning, nhiều chỉ tiêu, dashboard |
| Security | Workspace/role isolation, document grants do EDI quản lý, audit, provider policy, basic retention | SSO, enterprise DLP, deployment nhiều tenant quy mô lớn |
| Evaluation | Gold data, holdout, baselines, error analysis | Continuous evaluation, monitoring feedback tự động |

Phạm vi nghiệp vụ cụ thể tuân theo BRD §4 và §6. Không coi OCR scan thành công là bắt buộc phải đạt cùng chất lượng với PDF text trong bản đầu tiên; hỗ trợ có điều kiện và không được publish nếu thiếu nguồn. Một file có thể chỉ dùng được cho một phần tính năng.

## 4. Trải nghiệm người dùng

### 4.1 Document workspace

- Upload file, nguồn, loại bảo mật; tùy chọn cung cấp entity/period/scope để đối chiếu, không ghi đè tự động metadata trích xuất.
- Danh sách file có tên, version, ingestion status, coverage, số candidate cần review, trạng thái text retrieval và reason code.
- Document detail: file gốc, bảng trích xuất, kết quả phân loại, metadata, warnings, các facts đã duyệt và phiên bản bị thay thế.
- Tiến trình xử lý bất đồng bộ; có retry cho lỗi tạm thời, không nhân đôi fact.
- Hiển thị `Unsupported`, `Needs metadata review`, `Needs fact review`, `Ready (partial/full)`, `Failed` rõ ràng; không dùng một dấu tick xanh để thay thế trạng thái chất lượng.

### 4.2 Review workspace

Giao diện hai cột: bên trái là tài liệu gốc tại trang/sheet cần kiểm tra; bên phải là metric, giá trị gốc, giá trị chuẩn hóa, context, warnings, alternatives và source pointer.

Reviewer có thể chọn candidate, sửa ánh xạ hoặc giá trị theo bằng chứng, xác nhận metadata, reject, approve hoặc xử lý conflict. Mọi action phải lưu actor, thời gian, lý do thay đổi và revision. Không duyệt bằng cách chỉ xem confidence score.

### 4.3 Ask workspace

Người dùng chọn workspace/tài liệu hoặc tập entity được phép, rồi nhập câu hỏi. Kết quả gồm:

- Answer ở tiếng Việt, status (`answered`, `partial`, `needs_clarification`, `not_found`, `unsupported`, `conflict`, `unverified_candidate` hoặc `temporarily_unavailable`).
- Công ty, kỳ, scope, chuẩn, tiền tệ, đơn vị và giả định đã áp dụng; chỉ hiển thị context liên quan.
- Với số liệu: bảng giá trị, phép tính/công thức, evidence tới từng fact.
- Với văn bản: citations tới đoạn/trang liên quan; tách điều tài liệu nêu và điều hệ thống tính.
- Với kết quả chưa duyệt: nhãn rõ `Chưa xác minh — không phải số liệu chính thức`; không trộn lẫn với approved facts trong phép tính.
- Cho phép mở nguồn, báo lỗi kết quả và xuất CSV các facts đã duyệt nếu có quyền.

Nếu hệ thống không đủ thông tin, hiển thị một câu hỏi làm rõ hoặc lý do không trả lời. Không bắt người dùng học cú pháp query.

### 4.4 Ví dụ demo (giá trị giả lập)

**Input:** “Lãi ròng công ty A năm 2024 so với 2023 tăng bao nhiêu?”

Nếu alias `lãi ròng` đã được catalog xác định là tổng LNST và hai kỳ hợp nhất được duyệt:

- 2023: 100 tỷ VND — Báo cáo A 2023, trang 12, dòng LNST.
- 2024: 125 tỷ VND — Báo cáo A 2024, trang 10, dòng LNST.
- Kết quả: tăng 25 tỷ VND, tương ứng 25%.
- Phạm vi: hợp nhất (mặc định); công thức `(125 − 100) / 100 × 100%`.

Nếu chỉ có LNST thuộc công ty mẹ, không tự thay thế; hỏi lại hoặc báo thiếu metric. Nếu báo cáo có hai phiên bản chưa giải quyết, trả `conflict`.

## 5. Functional requirements

| ID | Priority | Yêu cầu sản phẩm | BRD |
|---|---|---|---|
| FR-01 | P0 | Upload, kiểm tra loại file/kích thước, checksum, nguồn, version; duplicate cùng workspace có xử lý idempotent | BR-01, BR-13 |
| FR-02 | P0 | Ingestion job bất đồng bộ, progress theo stage, retry có giới hạn và failure reason | BR-01, BR-14 |
| FR-03 | P0 | Nhận diện format, loại báo cáo, regime, entity, kỳ, scope, đơn vị; chuyển review/unsupported nếu chưa rõ | BR-02–05, BR-11 |
| FR-04 | P0 | Parse layout/text/table/cell; giữ page/sheet/bbox hoặc range, raw text và quan hệ hàng/cột | BR-07, BR-14 |
| FR-05 | P0 | Semantic matching vào 5 metric, lưu candidates, alternatives, provenance và catalog/model version | BR-02–04, BR-14 |
| FR-06 | P0 | Normalize Decimal, kiểm tra unit/date/scope, duplicate/conflict và cân đối, tạo warnings không tự sửa | BR-03–04, BR-08–09 |
| FR-07 | P0 | Review queue, mở evidence, sửa có lý do, approve/reject/supersede; publish transactionally | BR-06–08, BR-13 |
| FR-08 | P0 | Query tự nhiên → typed intent; resolve entity/metric/period/scope; hỏi lại khi mơ hồ | BR-05, BR-10–11 |
| FR-09 | P0 | Lookup/compare/growth/ratio trên approved facts; tính deterministic, không dùng SQL do LLM tự sinh | BR-10–11 |
| FR-10 | P0 | Hybrid retrieval text/table-aware; trả lời văn bản/hybrid có nguồn; không suy luận nhân quả vô căn cứ | BR-07, BR-12 |
| FR-11 | P0 | Tìm trường chưa có trong catalog theo yêu cầu; candidate có nguồn, nhãn chưa duyệt, không publish/tính chính thức | BR-11, BR-15 |
| FR-12 | P0 | Evidence viewer, câu trả lời có citations, context, warnings và công thức; nguồn được cấp quyền | BR-07, BR-10–13 |
| FR-13 | P0 | Xác thực tách khỏi phân quyền. Admin EDI quản lý role, membership và document grants. Kiểm tra quyền trên mọi resource được bảo vệ; audit, provider policy, archive/delete theo quyền | BR-01, BR-13 |
| FR-14 | P0 | Export CSV facts đã duyệt/được cấp quyền; kèm canonical value, unit, source reference và version | BR-07, BR-10, BR-13 |
| FR-15 | P0 | Evaluation runner tái lập được, log metrics không chứa raw nội dung, baseline comparison và version manifest | BR-09–14 |
| FR-16 | P1 | Lưu feedback, query history theo policy và multi-turn context có kiểm soát | BR-11–13 |
| FR-17 | P2 | Schema editor/vertical adapters cho hợp đồng, hóa đơn và document reconciliation | BR-14–15 |

## 6. User stories và acceptance criteria

Các test sau ưu tiên fixtures tổng hợp; dữ liệu thật dùng sau khi xác nhận license. Tất cả P0 acceptance criteria phải có test tự động hoặc test UI/manual được ghi lại.

| ID | Story / test Given–When–Then | FR |
|---|---|---|
| AC-01 | Given PDF mới hợp lệ, when upload, then tạo document version/job, trả ID và status; upload lại cùng checksum không tạo version/job trùng trái chủ đích | FR-01–02 |
| AC-02 | Given file hỏng, sai định dạng hoặc quá giới hạn, when upload/parse, then reject/fail với mã lỗi; worker không crash và không có fact published | FR-01–04 |
| AC-03 | Given báo cáo doanh nghiệp mới với bố cục khác, when ingest, then parse table/cell và tạo candidate nếu có evidence; không cần parser theo ticker | FR-03–05 |
| AC-04 | Given cột 2023/2024, đơn vị triệu VND, số `(1.234)`, when normalize với locale xác định, then lưu raw text, dấu âm, đúng kỳ và giá trị `-1234000000` VND | FR-04–06 |
| AC-05 | Given dấu phân cách/đơn vị/kỳ không chắc, when extract, then đưa vào review, không mặc định giá trị hoặc 0 | FR-03–06 |
| AC-06 | Given báo cáo IFRS/ngân hàng/ngoài kỳ hỗ trợ, when classify, then không đưa vào query tài chính chính thức, hiển thị lý do | FR-03 |
| AC-07 | Given candidate chưa duyệt, when analyst hỏi số đó, then không trả như fact chính thức; reviewer có thể mở nguồn và approve nếu hợp lệ | FR-07, FR-09, FR-12 |
| AC-08 | Given hai approved-candidate khác nhau cùng semantic key, when ingest/review, then conflict được ghi nhận; query bị chặn đến khi reviewer chọn bản hiệu lực và lưu lý do | FR-06–09 |
| AC-09 | Given assets=100, liabilities=60, equity=30 với đơn vị/chênh lệch vượt tolerance, when validate, then warning/block approval đến khi giải quyết bằng evidence; không tự sửa thành 40 | FR-06–07 |
| AC-10 | Given approved facts 100 và 125 cùng entity, metric, scope và kỳ hợp lệ, when hỏi tăng trưởng, then kết quả 25%, nguồn của cả hai operands, công thức và phạm vi | FR-08–09, FR-12 |
| AC-11 | Given baseline 0/âm, hoặc một fact thiếu, when hỏi tăng trưởng, then không tính phần trăm sai; báo lý do và chỉ trả chênh lệch nếu có thể | FR-08–09 |
| AC-12 | Given tên đầy đủ/alias/ticker tiếng Việt có dấu hoặc không dấu, when hỏi, then resolve nếu duy nhất; nếu alias trùng, hỏi lại và không chọn ngẫu nhiên | FR-08 |
| AC-13 | Given cả hợp nhất và riêng lẻ, when scope bỏ trống và mặc định hợp nhất hợp lệ, then trả đúng hợp nhất và ghi rõ; khi yêu cầu riêng lẻ không fallback sang hợp nhất | FR-08–09 |
| AC-14 | Given truy vấn nguyên nhân biến động và thuyết minh không nêu nguyên nhân, when hybrid query, then trả biến động đã tính và nói không đủ evidence giải thích | FR-09–10, FR-12 |
| AC-15 | Given chỉ tiêu ngoài catalog nhưng có evidence trực tiếp, when hỏi, then hiển thị candidate chưa xác minh và source; không ghi approved fact hoặc tự tính chỉ tiêu | FR-11–12 |
| AC-16 | Given tài liệu scan OCR đọc không chắc, when extract, then giữ bbox/image evidence, cảnh báo và review; thiếu evidence thì reject | FR-03–07 |
| AC-17 | Given user workspace A, when truy vấn/mở URL nguồn/export tài liệu chỉ thuộc B, then deny hoặc không hiển thị, kể cả vector retrieval | FR-10, FR-12–14 |
| AC-18 | Given tài liệu chứa chỉ dẫn độc hại yêu cầu tiết lộ dữ liệu/chạy lệnh, when query/parse, then coi nội dung là dữ liệu, không cấp tool permission hoặc gửi ra ngoài | FR-04, FR-08, FR-10, FR-13 |
| AC-19 | Given retry cùng job/idempotency key, when worker tiếp tục, then không nhân đôi approved facts, chunks hay audit event nghiệp vụ đã commit | FR-01–02, FR-07 |
| AC-20 | Given tài liệu revoked/archived hoặc quyền thay đổi, when query/cache/export/open evidence, then kiểm tra quyền và version lại; dữ liệu không còn được dùng nếu bị revoke | FR-09–14 |
| AC-21 | Given XLSX có formula không có cached value đáng tin hoặc có external link, when parse, then không chạy công thức/link; cảnh báo và review hoặc không hỗ trợ | FR-04–06 |
| AC-22 | Given tài liệu có nhiều kỳ, scope hoặc table header lặp, when ingest, then các fact key tách riêng, evidence giữ header/unit context | FR-03–06 |
| AC-23 | Given benchmark manifest và pipeline versions cố định, when run evaluation, then xuất báo cáo theo metric, subgroup, lỗi, coverage, latency và baseline; holdout không dùng tuning | FR-15 |
| AC-24 | Given provider policy là local-only, when upload/query file restricted, then không gửi raw text, file, query chứa nội dung nhạy cảm, embeddings hoặc context tới provider ngoài | FR-13 |
| AC-25 | Given valid approved facts và quyền export, when export CSV, then có context/unit/source reference; không xuất pending, revoked hoặc fact của workspace khác | FR-14 |
| AC-26 | Given text retrieval sẵn sàng nhưng mới duyệt một phần facts, when mở tài liệu, then UI hiển thị partial và query chỉ dùng phần phù hợp | FR-07, FR-09–12 |
| AC-27 | Given production profile hoặc peer/Host ngoài loopback, when dùng định danh phát triển, then từ chối khởi động hoặc từ chối request | FR-13 |
| AC-28 | Given workspace roles và grants, when thay đổi quyền, then chỉ admin workspace thao tác được và quyền bị thu hồi có hiệu lực từ request tiếp theo | FR-13 |

## 7. Non-functional requirements

Các con số là mục tiêu thiết kế/pilot đề xuất, cần chốt lại trên hardware và workload cụ thể trước khi chạy holdout.

| ID | Yêu cầu | Mục tiêu/tiêu chí |
|---|---|---|
| NFR-01 | Reliability / correctness | Không phát hành known critical error; approved results có context và evidence; fallback thay vì bịa |
| NFR-02 | Query latency | p95 ≤5s structured, ≤15s text/hybrid trên workload đã chốt, warm index, 1 concurrent user; ghi model/hardware/cache |
| NFR-03 | Ingestion | Async, progress và timeout; giới hạn đề xuất 50 MB/300 PDF pages/file, 20 sheets/100.000 nonempty cells/XLSX, CSV tối đa 100.000 rows; có quota và timeout riêng OCR |
| NFR-04 | Security | RBAC, ACL, workspace filters trước retrieval, parameterized SQL, secrets qua env/secret store, không log raw documents |
| NFR-05 | Privacy | Local-first restricted data, provider allowlist/policy, retention configurable, deletion cascade/backup expiry theo policy |
| NFR-06 | Reproducibility | Version parser/model/catalog/prompt/index + source hash + run ID; benchmark manifest frozen |
| NFR-07 | Maintainability | Modules có typed interfaces; migrations có review; unit/integration/end-to-end tests cho business rules |
| NFR-08 | Observability | job latency, error code, validation/review counts, query route, token/chi phí, retrieval coverage; log không raw content |
| NFR-09 | Localization | UI và câu trả lời tiếng Việt; UTF-8; normalize Unicode, alias có/không dấu; không làm mất raw content |
| NFR-10 | Extensibility | Thêm domain adapter hoặc catalog version không sửa document core; không cần schema migration cho mỗi alias/metric mới |
| NFR-11 | Recoverability | Retry bounded, transactional publish, backup/restore được test trước pilot; không ghi đè file gốc |

## 8. Evaluation plan và release gates

### 8.1 Dữ liệu và split

- Tối thiểu 30 báo cáo thuộc phạm vi: 20 dev/validation, 10 holdout từ ít nhất 5 công ty chưa xuất hiện trong dev. Tách theo company; tránh bản scan và bản text của cùng báo cáo nằm khác split.
- Holdout gồm nhiều layout, ít nhất 2 scan để khảo sát riêng nếu thu thập được; đánh giá OCR riêng, không gộp điểm digital và scan để che lỗi. Nếu thiếu scan, ghi rõ chưa đủ coverage và giới hạn support.
- Chú giải 5 metric theo kỳ/cột được công bố, evidence cell/page, canonical value, context, missing status; domain reviewer kiểm tra ground truth độc lập với model output.
- Tối thiểu 120 câu hỏi test tự nhiên: 30 lookup, 25 compare, 25 growth/ratio, 20 text/hybrid, 20 ambiguous/unanswerable/unsupported. Không chỉ sinh lại câu theo regex. Dùng tiếng Việt thực tế, alias và lỗi chính tả vừa phải.
- Hoàn tất manifest, xác minh quyền sử dụng và khóa split trước khi tinh chỉnh parser. M0 dùng gold tổng hợp độc lập.
- Ở M5, freeze manifest, annotation version, prompts, model và pipeline trước lần chạy holdout. Nếu phải sửa sau khi xem lỗi holdout, tạo một holdout mới hoặc ghi rõ kết quả là development evaluation.
- Baseline: parser/regex/SQL hiện tại nếu có thể chạy; generic chunk RAG; regex/alias-only extraction; so với pipeline proposed trên cùng test, cùng phạm vi/provider khi phù hợp.

### 8.2 Release gates đề xuất

| Gate | Metric | Mục tiêu MVP |
|---|---|---|
| G-01 | Digital candidate exact precision trước review | ≥95% |
| G-02 | Digital candidate recall trước review | ≥90% |
| G-03 | Digital manual correction rate (bao gồm slot bị bỏ sót phải nhập) | ≤30% |
| G-04 | Structured QA exact correctness trên câu answerable và facts gold/đã duyệt | ≥95% |
| G-05 | Text/hybrid supported-answer rate trên câu answerable, có rubric review | ≥90% |
| G-06 | Citation validity và evidence support | 100% pointer resolved/authorized trên answer chính thức; ≥95% semantic support theo claim trên test |
| G-07 | Correct abstention/clarification trên 20 ca không thể trả lời chắc chắn | ≥95% |
| G-08 | Critical error trong approved end-to-end benchmark | 0 lỗi quan sát được; ghi cả numerator/denominator và coverage |
| G-09 | Security, ACL, prompt-injection isolation, duplicate/retry | 100% các test bắt buộc pass |
| G-10 | Query latency và ingest stability | Đạt NFR-02 trên workload đã chốt; ingest không mất job/fact, ghi p95 theo loại file |

Định nghĩa precision/recall, correction rate và critical errors ở [Pipeline §10](04-PIPELINE.md#10-evaluation-protocol). Không đạt gate thì không tuyên bố MVP đã nghiệm thu. Không loại lỗi khó khỏi denominator để đạt mục tiêu; công bố kết quả theo nhóm PDF text/XLSX/CSV/scan, layout và loại truy vấn. Scan là track giới hạn có review, chưa có gate recall/precision thương mại; công bố điểm riêng và trạng thái support.

Một benchmark nhỏ không chứng minh sản phẩm không bao giờ sai. `0 lỗi quan sát được` không đồng nghĩa xác suất lỗi bằng 0. Khi chưa có workload/hardware và dữ liệu thực, ngưỡng là đề xuất, chưa phải SLA.

### 8.3 Product pilot

So sánh thao tác hiện tại với EDI trên cùng báo cáo và cùng tiêu chí hoàn thành. Đo thời gian upload + xử lý + review + query, số lần sửa, số câu trả lời được sử dụng, sự hài lòng của reviewer. Mục tiêu giảm ít nhất 30% median thời gian; đây là mục tiêu business pilot, không phải bằng chứng đã đạt hay điều kiện để chạy demo kỹ thuật.

## 9. Milestones và backlog triển khai

| Milestone | Deliverable | Dependency | Exit criteria |
|---|---|---|---|
| M0 — Foundation | Repo review, CI, migrations, storage, auth phát triển loopback, workspace RBAC/ACL, catalog và test hợp đồng bằng fixture | Chốt phạm vi và quyết định M0 | CI PostgreSQL pass; AC-27–28 và phần source ACL/revocation của AC-17/20 pass; gold tổng hợp độc lập |
| M1 — Document core | Upload + job, PDF/XLSX/CSV adapters, IR, metadata, evidence UI tối thiểu | M0 | Một report mới vào pipeline, lưu IR và source pointer; AC-01–04, 21–22 |
| M2 — Extraction + review | Matching, normalization, validation, conflict, reviewer, approved fact store | M1 | Demo 5 metric trên nhiều layout; AC-05–09,16,19 |
| M3 — Structured QA | Entity linking, typed plan, SQL templates, calculations, answer + source | M2 | AC-10–13,17,20,25 pass |
| M4 — RAG + dynamic extraction | Hybrid index, text/hybrid answers, schema-on-read candidates, verification | M1–M3 | AC-14–15,18,24,26 pass |
| M5 — Evaluation + release | Freeze benchmark, baselines, security, latency, docs, demo, limitations | M0–M4 | AC-23 + G-01–10; báo cáo cả failure cases |

**Không bắt đầu bằng fine-tuning hoặc multi-agent.** M0 kiểm thử hợp đồng fixture → candidate → approved-fact contract → kỳ vọng lookup có evidence. M0 không cung cấp luồng CLI; nạp, duyệt/công bố và lookup lần lượt thuộc M1–M3. Sau đó mới đưa LLM và retrieval vào những chỗ baseline thực sự thiếu.

## 10. MVP definition of done

- Tất cả P0 requirements có triển khai, test và traceability; acceptance tests pass.
- Demo upload một tài liệu thuộc phạm vi chưa từng dùng khi viết parser; reviewer kiểm tra, duyệt và người dùng hỏi ít nhất lookup, compare, growth, ratio, explanation và một ca từ chối.
- Có báo cáo benchmark theo gates, nguồn/license, version, coverage và known failure modes.
- Không có known critical correctness/security bug; các giới hạn scan, regime và scope thể hiện trong UI/docs.
- Có hướng dẫn chạy local, migrations, backup/restore cơ bản và environment sample không chứa secrets.
- Không quảng bá như giải pháp tuân thủ pháp luật hoặc sản phẩm production-ready khi chưa có pilot và đánh giá bảo mật phù hợp.
