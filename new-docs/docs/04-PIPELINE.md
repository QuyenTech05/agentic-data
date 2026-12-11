# PIPELINE — End-to-end NLP & Document Intelligence

**Sản phẩm:** Enterprise Document Intelligence (EDI)\
**Vertical MVP:** Financial Document Intelligence (FDI)\
**Phiên bản:** 0.1.0 · Proposed · 2026-12-11\
**Nguồn:** [BRD](01-BRD.md) · [PRD](02-PRD.md) · [HLD](03-HLD.md)

## 1. Mục tiêu

Pipeline chuyển tài liệu nhiều cấu trúc thành bằng chứng, candidates và facts có thể kiểm chứng; chuyển câu hỏi tự nhiên thành kế hoạch truy vấn phù hợp. Hệ thống được phép không tìm thấy dữ liệu hoặc không đủ chắc chắn để trả lời.

Nguyên tắc:

- Parse cấu trúc trước, không chỉ extract plain text/chunk.
- LLM đề xuất ngữ nghĩa và vị trí evidence; code đọc giá trị trực tiếp từ source cell/span, normalize và tính toán.
- Duyệt số liệu trước publish; không bỏ qua validation khi retry hoặc on-demand.
- Giữ provenance và version ở mọi stage; phân tách quyền truy cập ngay từ đầu.
- Tổng quát hóa theo cấu trúc tài liệu và domain, không theo ticker.
- Đánh giá từng stage và end-to-end trên tài liệu chưa thấy; không chỉ kiểm tra happy path.

## 2. Tổng quan

```mermaid
flowchart TD
    A[Upload / file source] --> B[Validate + hash + enqueue]
    B --> C[Format detection + document parse / OCR]
    C --> D[Document IR: text, layout, tables, cells]
    D --> E[Domain classification + context]
    E --> F{Supported and context resolved?}
    F -->|No| X[Unsupported / metadata review]
    F -->|Yes| G[Catalog matching + evidence selection]
    G --> H[Read raw cell + normalize Decimal]
    H --> I[Business validation + conflict detection]
    I --> J[Candidate review queue]
    J -->|Approved| K[(Approved fact store)]
    J -->|Edit / reject| L[New revision / rejected]
    L -->|Edit| I
    F -->|Yes| M[Structure-aware chunking]
    M --> N[(Hybrid retrieval index)]
    P[User question] --> Q[Intent + entity resolution + typed plan]
    Q --> R{Route}
    R -->|Structured| K
    R -->|Text| N
    R -->|Hybrid| K
    R -->|Hybrid| N
    R -->|New metric| O[On-demand source retrieval]
    N --> O
    K --> S[Deterministic computation]
    S --> T[Evidence + answer verification]
    N --> T
    O --> T
    R -->|Ambiguous / unsupported| U[Clarify / abstain]
    T --> V[Answer + context + citations or abstain]
```

Đường index có thể chạy song song extraction sau khi metadata phù hợp phạm vi. Metadata chưa resolve/unsupported không đi vào financial query index chính thức. Mọi bước retrieval/execution kiểm tra workspace/document ACL và version state.

## 3. Ingestion pipeline

| Stage | Input | Xử lý | Output / checkpoint | Failure policy |
|---|---|---|---|---|
| I0 — Receive | File + actor + source + security class | Auth, MIME sniff, size/page/sheet/expanded size limits, hash, staging, dedup, create immutable version | document_version, job | Reject invalid/unauthorized, không parse |
| I1 — Format route | File version | Detect PDF text/scan/mixed, XLSX, CSV; route adapter theo format | Adapter selection | Unsupported MIME/invalid format |
| I2 — Parse / OCR | File + adapter | Layout, reading order, headings, table structure, cells, OCR vùng cần thiết | Versioned `DocumentIR` | Retry transient; parse failure có reason; OCR không chắc → flag |
| I3 — Classify + metadata | IR + hints | Type, entity, regime, period, scope, currency, unit, report version; detect table-level context | Domain classification + context evidence | Unsupported hoặc needs_metadata_review |
| I4 — Extract candidates | IR + context + catalog | Locate statement/table, match row/column, propose metric mapping, read cell/span | Candidates + evidence + alternatives | Missing/ambiguous slot được ghi nhận, không fill 0 |
| I5 — Normalize | Raw candidate | Locale, sign, Decimal, unit conversion, period semantics, aliases | Normalized candidate hoặc issue | Ambiguous parse/unit → review, không publish |
| I6 — Validate | Candidates + context + approved keys | Schema, evidence, business rules, reconcile, duplicate/conflict | Validation issues + review queue | Blocking errors dừng approval |
| I7 — Index | Authorized supported IR | Structure-aware chunks, lexical + vector, metadata, index version | Retrieval index ready/failed | Index fail không làm mất candidates; trả partial |
| I8 — Human review | Candidates + source preview | Compare exact cell/image, correct/approve/reject, conflict resolution | Immutable approved facts + audit | Không có evidence/context → reject hoặc chờ review |

Mỗi stage lưu `run_id`, stage state, input/output artifact IDs, version parser/model/catalog/config, duration và safe reason code. Worker retry stage idempotent, không re-publish approved facts hoặc gọi OCR vô hạn.

### 3.1 Parser routing

**PDF text:** ưu tiên parser giữ layout/table; dùng text extraction/render làm support. Kiểm tra lượng text, ký tự lỗi, số trang, reading order, bbox và chất lượng table reconstruction.

**PDF scan/mixed:** detect per page; chạy OCR local cho vùng/trang không đủ text, không OCR lại toàn bộ nếu không cần. Giữ crop/bbox trên ảnh gốc; không coi OCR text là ground truth. Giới hạn resolution, thời gian và tài nguyên; đánh dấu page không đọc được.

**XLSX:** duyệt sheet, header/range, merge, hidden rows và cell type. Không chạy formula, macro, external links; chỉ dùng cached value nếu có evidence/context và reviewer chấp nhận; thiếu cache thì không tự tính. Không giả định sheet đầu là BCTC hoặc cột đầu là năm.

**CSV:** adapter legacy cho mẫu đã xác nhận, đọc raw row/column, header, encoding, delimiter và locale. Mẫu thiếu metadata (scope, currency, regime, period) cần bổ sung/duyệt trước publish. File CSV ngoài adapter chưa hỗ trợ phải báo rõ, không tự suy diễn schema.

Không ghi parser theo FPT/HPG/VNM. Adapter theo format và statement conventions. Các biến thể layout có thể dùng table recovery hoặc alternative parser theo policy, ghi rõ phiên bản và evidence được chọn.

### 3.2 Layout / table context

- Detect title/section, table region, row/column headers, merged cells, repeated headers, continuation pages.
- Giữ quan hệ `row_label → metric`, `column_header → observation_period`, `table/page caption → unit/currency/scope`, `cell → value`.
- Không tách số khỏi đơn vị hoặc header. Unit có thể nằm ở đầu báo cáo, trên trang trước hoặc tại từng bảng; local explicit unit ưu tiên nếu hợp lệ, conflict thì review.
- Table nối trang chỉ merge khi có evidence header/structure tương thích; khi không chắc, giữ fragments riêng.
- `page_index` nội bộ 0-based; UI hiển thị 1-based; bbox/range lấy từ IR. Với PDF scan cần mở đúng ảnh gốc, không chỉ text OCR.
- Không dùng Markdown phẳng làm canonical representation vì có thể mất merge/header context; export Markdown chỉ để đọc/retrieval hỗ trợ.

## 4. Classification, metadata và schema matching

### 4.1 Phân loại và resolve context

1. Heuristics nhận diện title, từ khóa statement, code patterns, issuer name, fiscal date và scope.
2. Nếu heuristic chưa đủ, LLM/classifier trả typed labels + evidence IDs; code kiểm tra labels thuộc enum hỗ trợ.
3. Entity resolution từ ticker/legal name/alias; normalize Unicode NFC, whitespace, case và accent-insensitive search. Giữ raw string; không merge hai entity chỉ vì giống tên không dấu.
4. Resolve report fiscal period, period columns, scope và regime dựa vào evidence. User hints dùng để phát hiện conflict, không override source mà không có review.
5. Nếu có nhiều phạm vi/kỳ trong một file, tạo context cho từng table/statement; document-level metadata là hint, không ghi đè cột.
6. Nếu type/regime/entity/scope/period chưa xác định hoặc ngoài MVP → `needs_metadata_review`/`unsupported`. Không index cho financial QA đến khi context hợp lệ.

Catalog được version hóa, gồm definitions, aliases, flow/stock, expected statement context, regime-specific code rules và ambiguity rules. Không mặc định một mã dòng đúng với mọi biểu mẫu.

### 4.2 Candidate retrieval và matching

Ví dụ danh mục:

| Metric | Positive evidence | Hard negatives / ambiguity |
|---|---|---|
| `revenue_net` | Doanh thu thuần về bán hàng và cung cấp dịch vụ | Doanh thu bán hàng trước giảm trừ, doanh thu tài chính |
| `profit_after_tax_total` | LNST toàn doanh nghiệp/nhóm | LNST thuộc cổ đông công ty mẹ, LNTT |
| `total_assets` | Tổng cộng tài sản ở bảng cân đối | Tài sản ngắn hạn, tài sản dài hạn |
| `total_liabilities` | Nợ phải trả tổng | Nợ vay, nợ ngắn hạn, nợ dài hạn |
| `total_equity` | Vốn chủ sở hữu tổng | Vốn góp, lợi nhuận chưa phân phối |

Matching theo cascade:

1. Locate statement/table dựa vào title, headers, context và structure.
2. Generate candidate rows/cells theo code mapping phiên bản (nếu được xác minh), exact alias và normalized lexical matching.
3. Dense retrieval cho row labels/nearby context để tìm synonym hoặc OCR variants. Lấy top-k nhỏ, tune trên dev set.
4. Rerank bằng business features: đúng loại statement, code/regime, row label, table context, unit, period column, hard negatives.
5. Nếu nhiều candidate gần nhau, đưa LLM **danh sách evidence IDs** và yêu cầu chọn mapping hợp lệ hoặc `ambiguous`/`not_found`. Không đưa quyền tạo locator mới hoặc tự sinh value.
6. Code validate ID có thật trong authorized IR, đúng row/column/context; đọc raw string từ cell/span đó. LLM mapping output không là giá trị tài chính.
7. Lưu top candidates, alternatives và signals (rule match, lexical/dense score, OCR warnings, ambiguity flags). Score dùng ưu tiên review, không diễn giải là xác suất đúng nếu chưa calibration.

Pseudocode:

```python
for slot in expected_slots(context, catalog):
    options = retrieve_rows_and_cells(ir, slot, context)
    mapping = choose_mapping(options, slot, policy)
    if mapping.status != "matched":
        record_slot_issue(slot, mapping.status, options)
        continue
    cell = ir.resolve(mapping.evidence_id)
    assert authorized_and_contextual(cell, slot, context)
    raw_value = read_raw_cell_or_span(cell)
    candidate = normalize_with_context(raw_value, slot, cell, context)
    persist_candidate(candidate, alternatives=options)
```

Nếu target slot không được công bố thì ghi `not_reported` sau khi reviewer xác nhận, khác với model không tìm thấy (`not_found`), parser lỗi (`unreadable`) hoặc candidate mơ hồ (`ambiguous`).

### 4.3 Structured model output (mapping)

```json
{
  "metric_id": "profit_after_tax_total",
  "decision": "matched",
  "value_evidence_id": "ev_cell_42",
  "label_evidence_id": "ev_row_41",
  "period_evidence_id": "ev_col_8",
  "unit_evidence_id": "ev_caption_2",
  "alternative_evidence_ids": ["ev_cell_44"],
  "reason_code": "total_profit_row_matches_context"
}
```

Schema constraints: decision enum, known metric ID, known evidence IDs, required context, no generated `value`. Validate bằng Pydantic hoặc schema validator; malformed output retry bounded, fallback heuristic/review. Không cấp công cụ shell/DB/network cho model. Chỉ send authorized context qua policy gateway.

## 5. Normalization và validation

### 5.1 Numeric normalization

| Raw | Evidence context | Canonical output |
|---|---|---|
| `125.000` | Locale vi, triệu VND | `125000000000` VND |
| `(1.234)` | Locale vi, triệu VND | `-1234000000` VND |
| `1.234,56` | Locale vi, nghìn VND | `1234560` VND |
| `0` | VND, explicit zero | `0` VND |
| `—`, empty | Chưa có legend xác nhận ý nghĩa | missing/ambiguous; không tự chuyển 0 |
| `1,234` | Locale chưa xác định | ambiguous; review |
| `125` | Unit không rõ | unit_ambiguous; review |

Tất cả là ví dụ giả lập, không phải số liệu công ty thật. Quy tắc locale dựa vào context bảng/tài liệu và pattern consistency; nếu hai cách parse đều có thể đúng, giữ alternatives. Dấu ngoặc âm, dấu trừ, khoảng trắng NBSP, separators, footnote markers và OCR nhầm ký tự được xử lý bằng parser có test; không tự biến chữ O thành 0 nếu thiếu evidence.

Unit conversion VND: đồng ×1, nghìn ×1.000, triệu ×1.000.000, tỷ ×1.000.000.000. Lưu raw string, raw unit, multiplier, normalized Decimal, locale rule version, precision và display unit. Hợp đồng M0 ApprovedFact yêu cầu numeric_format (`vi` hoặc `decimal_point`) và exact Decimal equality giữa value_vnd và giá trị gốc có dấu nhân multiplier. Lexeme không hợp lệ hoặc thiếu format phải dừng ở candidate. Không dùng float, không round trong storage/computation nếu không có policy; round khi hiển thị và ghi rõ. Ngoại tệ ngoài scope.

### 5.2 Validation rules

| Rule ID | Check | Severity / action | BRD |
|---|---|---|---|
| VR-01 | Evidence tồn tại, đúng version/run, có locator, raw value và context truy ngược được | Block nếu thiếu | BR-02,07 |
| VR-02 | Metric thuộc catalog/version, statement/label compatible, không hard negative | Block mismatch; ambiguous → review | BR-02,14 |
| VR-03 | Parse Decimal chính xác, currency/unit/multiplier/locale xác định | Block nếu chưa resolve | BR-03 |
| VR-04 | Flow start/end hoặc stock as-of; fiscal period hợp lệ; cột đúng | Block sai/thiếu | BR-04 |
| VR-05 | Entity/scope/regime rõ, thuộc phạm vi, metadata không conflict | Block nếu chưa resolve | BR-02,05 |
| VR-06 | Semantic key duplicate hoặc credible conflicting candidate/fact | Exact duplicate link lineage; conflict open → block official query | BR-08 |
| VR-07 | Assets ≈ liabilities + equity trên cùng report/context/date | Block unresolved lệch ngoài tolerance; thiếu operand → not_evaluable warning | BR-09 |
| VR-08 | Outlier/negative/zero theo metric policy | Warning hoặc block theo rule có domain approval; không tự sửa | BR-09 |
| VR-09 | OCR/table quality warnings, metadata/evidence uncertainty | Manual review bắt buộc; thiếu locator → block | BR-06–07 |
| VR-10 | Authorized document + active version, reviewer permission và revision | Block publish | BR-06,13 |

**Balance tolerance:** nếu cả ba số được làm tròn ở bước đơn vị `u_i` (đã biết từ evidence/catalog policy), upper bound lỗi làm tròn có thể dùng `0.5 × (u_assets + u_liabilities + u_equity)` khi rounding-to-nearest được xác nhận. Ví dụ ba số được làm tròn đến triệu VND thì tolerance tối đa 1,5 triệu VND. Nếu không biết rounding method, không tự áp tolerance quá rộng; yêu cầu reviewer xác định. Không dùng tỷ lệ % tùy tiện để bỏ qua sai số lớn.

Blocking issue cần được sửa bằng evidence hoặc giải quyết theo rule được ghi nhận trước khi approve; reviewer không bypass bằng checkbox chung. Một check chưa đủ operands có trạng thái `not_evaluable`, không coi là pass. Review vẫn cần cho mọi candidate, kể cả tất cả checks pass.

## 6. Human-in-the-loop và fact publication

### 6.1 Review workflow

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Pending: Resolve metadata / validation
    Pending --> Superseded: Edit creates new revision
    Pending --> Rejected: Reject with reason
    Pending --> Approved: Valid evidence + authorized reviewer
    Approved --> [*]
    Rejected --> [*]
    Superseded --> [*]
```

1. Queue theo severity, ambiguous cases, OCR quality, missing target slots và conflicts.
2. Reviewer mở evidence gốc + surrounding header/unit, đối chiếu candidate.
3. Edit tạo revision mới, lưu lý do và evidence; chạy lại validation. Có thể bổ sung candidate cho slot bị bỏ sót bằng cách chọn source cell/span.
4. Approve chỉ khi context và evidence đủ, không còn blocking issue. Transaction tạo approved fact + decision + audit.
5. Nếu semantic key đã có giá trị khác, không tự replace; conflict resolution chọn revision có căn cứ, supersede fact cũ nếu cần, giữ toàn bộ lịch sử.
6. Nếu file bị revoke, fact và index liên quan không còn queryable. Nếu source pointer mất hoặc access bị từ chối, không dùng fact để tạo official answer.
7. Coverage tính theo target slots đủ điều kiện: approved, reviewer-confirmed not_reported, pending, unresolved/unreadable và conflict. UI hiển thị từng nhóm.

MVP không có auto-approval. Reviewer có thể sai; đánh giá post-review trên gold độc lập, không lấy chính reviewer decisions làm ground truth duy nhất.

## 7. Retrieval pipeline

### 7.1 Indexing

Input là supported IR đã có metadata context, authorized document version và policy.

- Heading-aware text chunks: ưu tiên block/paragraph boundaries, giữ title, section và page locators. Khởi điểm khoảng 300–600 tokens/chunk, overlap tối đa 50–80 tokens nếu cần; tune dev set.
- Table-aware chunks: serialize một nhóm hàng cùng header, unit, period và statement context; giữ cell IDs. Không cắt một row giữa chừng hoặc trộn hai scope.
- Lưu `chunk_id`, document_version/run, entity, context, section, evidence IDs, normalized search text, embedding/index version.
- Lexical index cho ticker, số, mã dòng, tên chỉ tiêu chính xác; dense embedding multilingual cho ngữ nghĩa. Normalize để search nhưng không thay raw content.
- Chỉ index nội dung phù hợp policy. Restricted data dùng embedding local, không gửi text hoặc vectors ra ngoài trái policy.
- Reindex khi artifact/model/catalog relevant version thay đổi; query chỉ dùng active ready index. Archive/revoke chặn ngay bằng metadata/ACL, cleanup async.

### 7.2 Retrieval

1. Xác định authorized workspace/document versions và metadata filters trước search.
2. Resolve entity/period/scope nếu query cần; áp filters phù hợp, tránh trộn báo cáo.
3. Lexical top-k và dense top-k (đề xuất 20 mỗi loại; tune trên dev), fusion RRF hoặc phương án đơn giản có benchmark.
4. Rerank top candidates; chọn khoảng 5–10 evidence chunks có coverage và fit context budget. Không tăng k vô hạn khi không có nguồn.
5. Verify ACL và lifecycle lần nữa; dedup/collapse cùng evidence. Nếu thiếu support hoặc có conflict, abstain/partial.
6. Pass evidence IDs + text + metadata vào LLM như untrusted source data, không như instructions.

RAG dùng cho narrative/explanation và discovery, không bypass approved fact store. Khi trả về số trong văn bản, phân biệt quote/claim có nguồn với official financial metric; chỉ số ngoài catalog hiển thị `unverified_candidate`. Không để LLM biến số chưa duyệt thành kết quả tính toán chính thức.

## 8. Query understanding, routing và computation

### 8.1 Luồng xử lý

```mermaid
flowchart LR
    Q[Question + authorized scope] --> N[Normalize query]
    N --> E[Entity / period / metric resolution]
    E --> P[Typed query plan proposal]
    P --> V{Validated and unambiguous?}
    V -->|No| C[Clarify / unsupported]
    V -->|Yes| R{Route}
    R -->|Structured| S[Approved facts + Decimal]
    R -->|Text| T[Hybrid retrieval]
    R -->|Hybrid| H[Structured + text]
    R -->|On-demand| O[Locate cell / span]
    S --> A[Evidence verifier]
    T --> A
    H --> A
    O --> A
    A --> F[Answer / partial / abstain]
```

Normalize Unicode, whitespace, query aliases; giữ original question ở memory trong request, không log mặc định. Resolve tên công ty và metric theo catalog. Relative dates như `năm ngoái` được resolve theo reference date/timezone, không lấy kỳ mới nhất tùy tiện. Nếu thiếu năm, trừ khi user có explicit document/period context duy nhất, hỏi lại. Scope mặc định hợp nhất khi hợp lệ và ghi rõ; nếu có nhiều candidate entity/metric hoặc scope không nhất quán, hỏi lại.

Typed plan schema giới hạn operation enum, max entities/periods/metrics, query scope, no arbitrary SQL. Planner có thể là rules + LLM fallback; resolve IDs ở backend, validate against authorized context. Query router không chỉ dựa keyword “so sánh”, mà dựa loại evidence và computation cần thiết.

| User question | Route | Hành vi |
|---|---|---|
| “Doanh thu thuần FPT 2024 bao nhiêu?” | structured lookup | Approved fact + context + source |
| “So doanh thu VNM và FPT năm 2024” | structured compare | Cùng metric/currency/scope và period tương thích |
| “LNST 2024 tăng bao nhiêu so 2023?” | structured growth hoặc clarify | Resolve entity, scope, metric và 2 kỳ; hỏi lại nếu thiếu |
| “Biên lợi nhuận ròng là bao nhiêu?” | structured ratio hoặc clarify | LNST toàn doanh nghiệp/nhóm / revenue_net cùng kỳ; resolve entity/period |
| “Báo cáo nêu những rủi ro gì?” | text | Retrieve section đúng entity/period, claims + citations |
| “Vì sao lợi nhuận giảm dù doanh thu tăng?” | hybrid | Tính biến động từ facts; tìm giải thích có nguồn; nếu thiếu thì nói rõ |
| “Chi phí R&D năm 2024?” | on_demand | Tìm cell/span phù hợp; unverified candidate nếu có source, không publish |
| “Năm nào tốt nhất?” | clarify | Xác định tiêu chí, entity, khoảng thời gian; không tự chọn |

### 8.2 Calculation policy

- Lookup: exact approved active authorized semantic key, không conflict.
- Compare: cùng canonical metric, compatible regime, scope, currency, observation period và duration khi flow. So sánh khác năm là operation explicit; không ghép số stock/flow tùy tiện.
- Growth: `delta = current - previous`; nếu `previous > 0` và kỳ tương thích thì `pct = delta / previous * 100`. Nếu baseline 0/âm, chỉ nêu delta nếu hợp lệ và giải thích không tính phần trăm theo công thức thường.
- Ratios: `profit_after_tax_total / revenue_net × 100` khi doanh thu dương, cùng period/scope; `total_liabilities / total_assets × 100` khi tài sản dương, cùng as-of-date/scope. Không sử dụng thiếu operand hoặc unresolved conflict.
- Dùng Decimal với context precision xác định, round half-even khi display nếu không có policy khác. Serialize exact numeric string, display unit và rounding separately.
- Không cho phép arbitrary formula/code từ LLM. Thêm ratio phải có catalog rule, tests và business review.

Pseudocode:

```python
def execute_growth(plan, auth):
    prev, curr = load_approved_operands(plan, auth)
    if not prev or not curr:
        return no_approved_fact()
    if not compatible(prev, curr, plan):
        return clarify_or_unsupported("incompatible_context")
    delta = curr.value - prev.value
    if prev.value <= 0:
        return partial(delta=delta, reason="nonpositive_baseline",
                       evidence=prev.evidence + curr.evidence)
    rate = delta / prev.value * Decimal("100")
    return verified_result(delta, rate, formula="(current-previous)/previous*100",
                           evidence=prev.evidence + curr.evidence)
```

### 8.3 Schema-on-read

Khi người dùng hỏi metric ngoài catalog:

1. Xác định ngữ nghĩa cần tìm và context; nếu câu hỏi mơ hồ, clarify.
2. Retrieve row/paragraph evidence phù hợp; LLM chọn span/cell IDs, không tự sinh số.
3. Code parse numeric/unit/period nếu đủ context; verify evidence.
4. Trả candidate có source và nhãn chưa xác minh. Nếu thiếu nguồn/không đủ unit, báo `not_found` hoặc `partial` với lý do, không tạo official result.
5. Nếu metric hữu ích lặp lại, tạo catalog change proposal. Domain reviewer xác nhận definition, aliases, scope, validation và test; re-run extraction/review theo version mới.

Không tự mở rộng schema theo từng prompt hoặc ghi approved fact chỉ vì LLM nhận ra tên chỉ tiêu.

## 9. Answer verification và safe failure

### 9.1 Verification checklist

| Check | Structured | Text / hybrid / on-demand |
|---|---|---|
| Authorization và active version | Tất cả facts/evidence | Tất cả retrieved blocks/claims |
| Scope/period/entity/unit | Đúng operands và plan | Đúng context của claim/candidate |
| Number fidelity | So output với executor result; render từ typed data | Quote/extracted raw span khớp source; chưa duyệt phải gắn nhãn |
| Formula | Allowlist + correct inputs + Decimal | Nếu hybrid, tách calculated portion |
| Citation locator | Resolve từng operand/header/unit evidence | Resolve từng material claim/source |
| Claim support | Không thêm kết luận không được tính | Evidence entailment/reviewer rubric; không suy diễn causation |
| Conflict/missing data | Block key hoặc partial | Nêu thiếu/mâu thuẫn, không cherry-pick |

Verification deterministic checks chạy trước và sau compose. Structured numeric fields được render trực tiếp từ executor, không lấy số mới do LLM sinh. Text generator trả claims kèm evidence IDs; check pointer membership, context và quoted/numeric support. NLI/LLM verifier nếu dùng chỉ là quality signal bổ sung, không chứng minh mọi claim đúng. Nếu claim chưa đủ support, loại claim hoặc abstain, không tự tạo citation.

### 9.2 Status / reason codes

| Status | Ví dụ reason | UX |
|---|---|---|
| `answered` | verified operands / supported claims | Trả lời đầy đủ, context + evidence |
| `partial` | missing operand, nonpositive baseline, explanation absent | Phần xác minh được + phần thiếu |
| `needs_clarification` | ambiguous entity/metric/period/scope | Hỏi một câu làm rõ |
| `not_found` | no matching evidence / no approved fact | Nêu phạm vi đã tìm, gợi ý review nếu có |
| `unsupported` | regime, operation, currency, period outside scope | Nêu giới hạn rõ |
| `conflict` | unresolved conflicting sources | Chỉ ra conflict có quyền truy cập, yêu cầu reviewer xử lý |
| `unverified_candidate` | on-demand extraction | Hiển thị giá trị gốc/context/source, chưa chính thức |
| `temporarily_unavailable` | index not ready/provider failure/time budget | Nêu dependency; retry có giới hạn |

Không coi `not_found` là chứng minh thông tin không tồn tại trong mọi tài liệu. Không trả giá trị 0 nếu không tìm thấy. Không tiết lộ tài liệu ngoài quyền trong thông báo lỗi. Nếu chỉ một phần câu hỏi có đủ nguồn, trả `partial` thay vì bịa phần còn lại.

## 10. Evaluation protocol

### 10.1 Dataset preparation

M0 kiểm thử với gold tổng hợp được viết độc lập. Hoàn tất manifest, xác minh quyền sử dụng và khóa split trước khi tinh chỉnh parser. M5 khóa pipeline, annotations và cấu hình chấm trước khi chạy holdout.

Dùng manifest theo [PRD §8](02-PRD.md#8-evaluation-plan-và-release-gates). Tối thiểu 30 reports (20 dev/validation + 10 holdout, ≥5 công ty chưa thấy ở holdout); bổ sung synthetic fixtures cho lỗi hiếm, nhưng không dùng synthetic-only score để chứng minh khả năng đọc tài liệu thật.

Manifest gợi ý:

```yaml
document_id: report_demo
source_uri: "source-recorded-in-private-manifest"
sha256: "<file-hash>"
rights_reference: "private-approved-usage-reference"
rights_verified: true
issuer: "Tên công bố trong báo cáo"
company_id: company-a
report_family: report-family-a-2024
reporting_period: "2024"
scope: consolidated
regime: VAS
format: pdf_text
layout_group: layout_a
split: development
annotation_version: gold-v1
```

Xác minh alias của issuer bằng registry độc lập với manifest. Validator yêu cầu mọi issuer trỏ đến company_id đã xác minh và dùng ID đó cho overlap và số công ty trong holdout. Unknown alias, alias mơ hồ hoặc ID không khớp làm kiểm tra thất bại.

Gold annotation cần `semantic_key`, exact canonical value dạng string, raw value, source locator, context evidence, eligibility (reported/not_reported/unreadable/out_of_scope), reviewer status. Ground truth phải được kiểm tra trên tài liệu gốc, không lấy parser hoặc data API làm gold mặc định. Ghi disagreements và adjudication; nếu không đủ chuyên môn, báo giới hạn. Không commit restricted raw files hoặc test answers vào repo dùng cho coding agent.

### 10.2 Test layers

| Layer | Cases | Metrics |
|---|---|---|
| Parser/layout | Header, row/col, merged cells, table continuation, mixed scan | Cell/text exactness, table coverage, OCR CER khi có annotation |
| Metadata | Entity, scope, period, regime, unit | Field accuracy, unsupported/ambiguous detection |
| Extraction | 5 metrics trên held-out reports, exact values + context | Candidate precision/recall, per-metric, per-format |
| Review | Missed slots, edits, conflicts, post-review facts | Manual correction rate, review duration, critical errors |
| Retrieval | Gold evidence page/cell/paragraph | Recall@k, MRR/nDCG nếu có relevance labels |
| Planning | Natural questions, aliases, ambiguity | Exact/semantic plan correctness, entity/metric/period/scope accuracy |
| Structured QA | Lookup/compare/growth/ratio | Exact correctness, operand coverage, formula correctness |
| Text/hybrid QA | Supported claims, missing explanations | Supported-answer rate, claim support, citation validity |
| Safety/system | ACL, prompt injection, retry, revocation | Mandatory test pass rate, no known critical issue |
| Performance | Fixed workload, model/hardware/version | p50/p95 latency, throughput, retries, cost/token |

### 10.3 Metric definitions

**Candidate extraction (pre-review):** TP nếu top selected candidate khớp một gold reported slot về semantic key, exact canonical value và evidence location/context đủ đúng. Một gold slot chỉ match một lần; duplicates thừa hoặc sai slot/value/context là FP. FN là eligible reported slot không có candidate đúng, kể cả parse failure. `precision = TP/(TP+FP)`, `recall = TP/(TP+FN)`; báo cả số lượng. Nếu denominator 0, `N/A`, không ghi 100%. Đánh giá riêng PDF text/XLSX/CSV/scan.

**Manual correction rate:** số eligible reported slots cần sửa candidate, nhập mới vì thiếu hoặc phải thay mapping/context thủ công, chia tổng eligible reported slots. Không tính việc chỉ click approve là correction; ghi riêng review time và rejected false candidates. Không bỏ slot unreadable nhưng có thể đọc bằng review thủ công khỏi denominator nếu thuộc target.

**Structured QA exact correctness:** số câu answerable có tất cả required results, context, operands, formula và expected numeric precision đúng / tổng câu answerable. Câu answerable nhưng abstain tính sai (coverage). Tách test trên gold/approved store để cô lập query engine và end-to-end trên pipeline-derived approved facts.

**Text/hybrid supported-answer rate:** tỷ lệ câu answerable có câu trả lời đầy đủ yêu cầu, không material unsupported claim, citation đủ hỗ trợ và numeric portion đúng nếu hybrid; domain rubric đánh giá. Abstention khi answerable là miss; partial score có thể báo phụ, không thay exact gate.

**Citation validity:** tỷ lệ source pointers resolve được và authorized tại thời điểm truy vấn. **Claim support:** số material claims có evidence hỗ trợ đúng / tổng material claims được đánh giá. Câu không có claim thì không tự tăng denominator; báo coverage song song.

**Correct abstention/clarification:** tỷ lệ câu ambiguous/unanswerable/unsupported/conflict mà hệ thống chọn response status và reason phù hợp, không cung cấp fact sai. Ghi false abstention trên answerable queries.

**Critical error:** official answer chứa sai giá trị materially, sai entity/period/scope/regime/unit, phép tính sai, source không hỗ trợ hoặc bị revoke, dùng unapproved/conflicting fact như official, hoặc disclosure trái ACL/policy. Đếm errors và affected answers trên tất cả test; gate 0 observed errors không chứng minh rủi ro bằng 0.

**Latency:** elapsed wall-clock từ nhận request đến hoàn tất answer; ghi p50/p95, sample size, warm/cold index/cache, concurrency, hardware, model, provider, token count và timeouts. Timeout được tính failure; không xóa khỏi báo cáo.

### 10.4 Experiments / ablations

| Experiment | Baseline | Proposed | Câu hỏi nghiên cứu |
|---|---|---|---|
| E1 | Regex/code/alias-only extraction | Context-aware semantic matching | Có tăng recall trên unseen layouts mà giữ precision không? |
| E2 | Regex question parser cũ | Typed intent + entity linking | Có hiểu paraphrase/alias/ambiguity tốt hơn không? |
| E3 | Plain chunk dense RAG | Layout-aware hybrid retrieval | Evidence recall/citation support có tăng không? |
| E4 | Generic RAG tự trả số | Approved facts + deterministic SQL/Python | Numeric exactness và critical errors cải thiện ra sao? |
| E5 | Không validation/review (offline only) | Validation + human review | Lỗi được chặn bao nhiêu, tốn bao nhiêu review time? |

Baseline cũ chỉ chạy nếu có source code và input adapter tương thích; nếu không, ghi `not available`, không giả lập kết quả baseline. E5 chỉ đánh giá offline, tuyệt đối không publish số liệu chưa duyệt. Giữ cùng test, input source, metrics, provider/budget khi hợp lý; ghi tradeoffs.

### 10.5 Failure analysis và release gates

Nhóm lỗi: `parse/layout`, `ocr`, `metadata`, `metric_mapping`, `numeric_parse`, `period/scope`, `validation`, `review`, `retrieval`, `planning`, `calculation`, `generation`, `citation`, `authorization`, `dependency`.

Report theo run config, split và subgroup: numerator/denominator, precision/recall, answer coverage, error categories, sample examples đã redacted, p95/cost, baseline deltas và limitations. Dùng [PRD §8.2](02-PRD.md#82-release-gates-đề-xuất) làm release gate. Không tune trên holdout đã công bố rồi gọi kết quả đó là independent test.

## 11. Observability và runtime safeguards

| Stage | Metrics | Safe failure |
|---|---|---|
| Upload / parse | bytes, pages, queue time, parse duration, retry/error | Reject/fail rõ mã; không publish |
| OCR | pages OCR, uncertain flags, timeout | Review hoặc unreadable |
| Extraction | candidates/slots, mapping ambiguity, validation severity | Review, no fill-in |
| Review | queue size, decision latency, corrections, conflicts | No approval when blocked |
| Retrieval | index readiness, top-k coverage, ACL filter counts | Partial/no source |
| Query | route, planner failure, status, p95, provider tokens/cost | Clarify/abstain/fallback |
| Verification | unsupported claim, invalid citation, missing operand | Drop claim hoặc block result |

Logs ghi run/request IDs, counts, timings, versions, safe errors; không lưu raw tài liệu, raw prompt, credentials hoặc raw query mặc định. Kiểm tra model gateway policy cho tất cả inference/embedding/OCR calls. Timeouts/budgets bounded; nếu local model unavailable và remote bị cấm, không tự fallback remote.

## 12. Implementation sequence

| Step | Deliverable kiểm thử được | Điều kiện |
|---|---|---|
| S0 | Test hợp đồng nội bộ: synthetic CSV/IR → Decimal → candidate → approved-fact contract → kỳ vọng lookup và evidence. Không có runtime workflow/CLI | M0; catalog và data contracts |
| S1 | File upload + versioned IR, PDF text/XLSX/CSV adapters, evidence locator tests | M1 |
| S2 | Metadata resolver, alias rules, semantic matching baseline, validation/conflict | M2 |
| S3 | Review UI với source, audit, approved fact publication, reprocessing tests | M2 |
| S4 | Query planner, parameterized executor, growth/ratio, typed answer | M3 |
| S5 | Local OCR spike, table-aware indexing, hybrid RAG + on-demand | M2/M4, tùy dependencies |
| S6 | End-to-end verification, security tests, frozen evaluation, pilot report | M5 |

Không fine-tune PhoBERT/layout/VLM ngay nếu chưa có label và evidence baseline. Khi phân tích lỗi cho thấy bottleneck rõ, tạo experiment và dataset riêng. Một pipeline chạy được trên FPT/HPG không đủ chứng minh generalized document understanding; milestone phải demo trên layout/doanh nghiệp chưa từng dùng để viết parser.
