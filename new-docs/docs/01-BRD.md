# BRD — Business Requirements Document

**Sản phẩm:** Enterprise Document Intelligence (EDI)\
**Vertical MVP:** Financial Document Intelligence (FDI)\
**Phiên bản:** 0.1.0 · Draft for review · 2026-12-11\
**Liên quan:** [PRD](02-PRD.md) · [HLD](03-HLD.md) · [Pipeline](04-PIPELINE.md)

## 1. Executive summary

Doanh nghiệp có nhiều thông tin quan trọng nằm trong PDF, Excel, file scan và các tài liệu không theo một cấu trúc thống nhất. Nhân viên phải mở từng file, tìm số liệu, sao chép sang bảng tính, đối chiếu nhiều nguồn và giải thích chênh lệch. Các bước này tốn thời gian, khó tái sử dụng, dễ nhầm kỳ báo cáo hoặc đơn vị; chatbot thông thường có thể sinh câu trả lời trông hợp lý nhưng thiếu bằng chứng.

EDI chuyển tài liệu thành một lớp tri thức có cấu trúc và có nguồn gốc, đồng thời cho phép hỏi bằng ngôn ngữ tự nhiên. Hệ thống không thay thế chuyên gia kế toán; nó giảm phần đọc/tìm/nhập liệu thủ công và cung cấp một quy trình để con người kiểm tra kết quả.

**Giá trị cốt lõi:** tìm đúng thông tin, hiểu đúng ngữ cảnh, tính đúng số và chỉ ra nguồn gốc — kể cả khi tài liệu của các doanh nghiệp có bố cục khác nhau.

## 2. Business problem và cơ hội

| ID | Vấn đề | Hậu quả | Năng lực cần có |
|---|---|---|---|
| BP-01 | Mỗi công ty trình bày báo cáo khác nhau | Parser và thao tác thủ công không tái sử dụng | Document parsing + semantic mapping |
| BP-02 | Cùng một chỉ tiêu có nhiều tên, đơn vị và kỳ | Nhầm doanh thu, lợi nhuận, tỷ đồng/triệu đồng | Canonical metrics + metadata + validation |
| BP-03 | Người dùng hỏi tự nhiên, không theo mẫu | Regex không hiểu cách diễn đạt mới | Entity linking + semantic parsing |
| BP-04 | Câu trả lời số liệu có thể sai nhưng khó phát hiện | Quyết định dựa trên số không đáng tin | Evidence, review và deterministic calculation |
| BP-05 | Báo cáo có văn bản và bảng, thông tin rải rác | Khó giải thích biến động/chênh lệch | Hybrid retrieval + source-grounded answer |
| BP-06 | Báo cáo có nhiều phiên bản, nguồn hoặc phân quyền | Dùng nhầm bản cũ, lộ tài liệu | Versioning, audit, access control |

Các vấn đề trên là giả thuyết sản phẩm từ bối cảnh dự án, chưa phải kết quả khảo sát doanh nghiệp. Cần xác thực bằng quan sát quy trình làm việc thật.

## 3. Người dùng và stakeholder

| Persona | Mục tiêu | Quyền nghiệp vụ MVP |
|---|---|---|
| Analyst / kế toán / chuyên viên nghiên cứu | Nạp báo cáo, hỏi đáp, so sánh, xem nguồn | Upload, đọc, truy vấn, xuất kết quả được phép |
| Reviewer / chuyên gia nghiệp vụ | Kiểm tra số liệu, loại bỏ ánh xạ sai, xử lý mâu thuẫn | Quyền Analyst + duyệt/từ chối/sửa theo evidence |
| Workspace Admin | Quản lý người dùng, tài liệu và chính sách dữ liệu | Gán vai trò workspace và quyền tài liệu trong EDI, archive/revoke, audit, cấu hình provider |
| Product owner / technical owner | Chốt MVP và tiêu chí nghiệm thu | Quản lý backlog, benchmark, phiên bản nghiệp vụ |

MVP có thể do một người đảm nhiệm nhiều persona, nhưng mọi hành động duyệt phải có actor và timestamp; giao diện không được coi upload là đã duyệt.

## 4. Phạm vi nghiệp vụ

### 4.1 In scope — MVP

- Báo cáo tài chính tiếng Việt của doanh nghiệp phi tài chính, theo VAS, năm tài chính 2023–2025, tiền tệ VND; nhận diện được kỳ báo cáo và ngày cuối kỳ.
- Báo cáo năm hợp nhất hoặc riêng lẻ có metadata xác định. Các kỳ so sánh được xử lý theo ngữ cảnh cột, không mặc định theo tên file.
- PDF có lớp text; XLSX có dữ liệu bảng (không macro, không chạy công thức); CSV theo mẫu hiện tại/adapter tương thích; PDF scan có OCR và review bắt buộc, hỗ trợ có điều kiện.
- Tra cứu 5 chỉ tiêu chuẩn, so sánh, tăng trưởng, một số tỷ số; hỏi đáp phần thuyết minh/văn bản kèm bằng chứng.
- Trích xuất theo yêu cầu cho trường chưa định nghĩa, nếu tìm được nguồn; hiển thị dưới dạng ứng viên chưa xác minh, không sử dụng làm số liệu chính thức.
- Quản lý tài liệu, phiên bản, duyệt, audit, quyền truy cập và xuất kết quả đã duyệt.

### 4.2 Out of scope — MVP

| Hạng mục | Hướng tương lai |
|---|---|
| IFRS, ngân hàng, bảo hiểm, chứng khoán, chuẩn/mẫu báo cáo ngoài phạm vi | Domain adapter và benchmark riêng |
| Năm tài chính bắt đầu từ 2026 trở đi, kỳ quý/nửa năm, ngoại tệ hoặc quy đổi tỷ giá | Mở rộng catalog/regime/period sau khi xác nhận |
| Hợp đồng, hóa đơn, PO, đối soát 3 bên, Word/email | Vertical mới sử dụng document core |
| Dự báo chứng khoán, khuyến nghị đầu tư, tự động hạch toán hoặc ghi ERP | Không thuộc MVP; cần đánh giá rủi ro và quy trình riêng |
| Sửa file gốc, truy cập dữ liệu không được cấp quyền, crawl dữ liệu đại trà | Không hỗ trợ |

MVP không cam kết đọc đúng mọi layout. Tài liệu vượt phạm vi vẫn có thể được lưu như file gốc nếu chính sách cho phép, nhưng không được đưa vào financial query chính thức; trạng thái `unsupported` và lý do phải rõ.

## 5. Quy trình AS-IS và TO-BE

**AS-IS:** Nhận file → xác định công ty/kỳ → đọc bảng → nhập Excel → kiểm tra → tổng hợp → trả lời → khi có sai sót phải quay lại tìm trang nguồn.

**TO-BE:**

```mermaid
flowchart TD
    A[Analyst upload tài liệu] --> B[Hệ thống phân loại và đọc cấu trúc]
    B --> C{Trong phạm vi?}
    C -->|Không hoặc mơ hồ| U[Unsupported hoặc review metadata]
    C -->|Có| D[Đề xuất chỉ tiêu + bằng chứng]
    D --> E[Chuẩn hóa và kiểm tra]
    E --> F[Reviewer xem số cạnh tài liệu gốc]
    F -->|Từ chối| G[Chỉnh ánh xạ hoặc loại ứng viên]
    G --> E
    F -->|Duyệt| H[Published approved facts]
    H --> I[Analyst hỏi bằng tiếng Việt]
    I --> J[Tra cứu / tính toán / tìm thuyết minh]
    J --> K[Trả lời kèm nguồn hoặc từ chối có lý do]
```

Một tài liệu có thể sẵn sàng hỏi phần văn bản trước khi toàn bộ số liệu được duyệt, nhưng trạng thái và giới hạn đó phải được hiển thị rõ ràng. Chỉ facts được duyệt mới vào truy vấn số liệu chính thức.

## 6. Danh mục nghiệp vụ ban đầu

Các metric sau là đề xuất, phải được domain reviewer xác nhận trước khi khóa benchmark.

| Metric ID | Tên nghiệp vụ | Loại | Nguồn thường gặp / ngữ nghĩa |
|---|---|---|---|
| `revenue_net` | Doanh thu thuần | Flow | Doanh thu thuần về bán hàng và cung cấp dịch vụ; không đồng nhất với doanh thu tài chính hoặc doanh thu gộp |
| `profit_after_tax_total` | Lợi nhuận sau thuế toàn doanh nghiệp/nhóm | Flow | Tổng LNST của doanh nghiệp hoặc cả nhóm hợp nhất, không mặc định là phần thuộc cổ đông công ty mẹ |
| `total_assets` | Tổng tài sản | Stock | Giá trị tổng tài sản tại ngày cuối kỳ |
| `total_liabilities` | Tổng nợ phải trả | Stock | Tổng nghĩa vụ nợ phải trả, không đồng nhất với nợ vay |
| `total_equity` | Tổng vốn chủ sở hữu | Stock | Vốn chủ sở hữu toàn doanh nghiệp/nhóm theo phạm vi báo cáo |

Không cố định mã dòng kế toán dùng cho mọi kỳ và biểu mẫu. Mã dòng, alias và ngữ cảnh được lưu theo phiên bản catalog và regime.

**Các phép toán hỗ trợ:**

| Operation | Điều kiện | Kết quả |
|---|---|---|
| Lookup | Fact đã duyệt, đúng context | Giá trị và evidence |
| Compare | Cùng metric, đơn vị, phạm vi, kỳ tương thích | Giá trị từng đối tượng, chênh lệch theo yêu cầu |
| Growth | Cùng entity/metric/scope; kỳ tương thích; baseline dương | `(current - previous) / previous × 100%` |
| Net profit margin | LNST toàn nhóm / doanh thu thuần; cùng kỳ và scope; doanh thu dương | `%` |
| Liabilities-to-assets | Tổng nợ / tổng tài sản; cùng ngày cuối kỳ và scope; tài sản dương | `%` |

Tăng trưởng với baseline bằng 0 hoặc âm, tỷ số có mẫu số không dương, kỳ không tương thích: không tính phần trăm theo công thức thông thường; có thể trả số gốc và chênh lệch tuyệt đối nếu có đủ dữ liệu. Không tự coi tỷ số cao hơn là doanh nghiệp tốt hơn.

## 7. Business requirements và business rules

| ID | Yêu cầu / quy tắc bắt buộc | Lý do |
|---|---|---|
| BR-01 | Một tài liệu có định danh, checksum, workspace, phiên bản, nguồn và metadata; không ghi đè bản gốc | Truy vết và tái lập |
| BR-02 | Một fact tài chính phải xác định `entity`, `metric`, `period`, `scope`, `accounting_regime`, `currency`, `value`, `unit` và evidence; metadata chưa rõ thì không publish | Không nhầm dữ liệu |
| BR-03 | Chuẩn hóa tiền VND bằng Decimal; bảo toàn số gốc, dấu, đơn vị và quy tắc chuyển đổi; thiếu/không đọc được khác 0 | Độ chính xác số |
| BR-04 | Chỉ tiêu flow lưu khoảng kỳ; stock lưu ngày quan sát cuối kỳ. Cột hiện tại và so sánh không suy ra từ tên file | Đúng ngữ cảnh |
| BR-05 | Tách hợp nhất/riêng lẻ, chuẩn kế toán, phiên bản và loại profit. Mặc định hợp nhất nếu có và không có mơ hồ đáng kể; ghi rõ mặc định. Nếu người dùng hỏi riêng lẻ thì không thay bằng hợp nhất | Đúng đối tượng |
| BR-06 | Mọi candidate được người có quyền duyệt trước khi trở thành approved fact; sửa phải có evidence và lý do; thiếu evidence thì reject | Human accountability |
| BR-07 | Mỗi fact có lineage đến tài liệu, page/table/cell hoặc sheet/range, và evidence metadata tương ứng; với CSV có row/column, số liệu không nguồn không được dùng | Kiểm tra được |
| BR-08 | Phát hiện duplicate/conflict theo semantic key; không tự ghi đè hoặc chọn số mới nhất khi nguồn mâu thuẫn; reviewer xác nhận phiên bản được sử dụng | Kiểm soát restatement |
| BR-09 | Kiểm tra định dạng, đơn vị, scope, period, giới hạn nghiệp vụ, phép cân đối `assets = liabilities + equity` nếu có đủ facts tương thích; lệch thì review | Chất lượng dữ liệu |
| BR-10 | Chỉ approved, active, authorized facts được tính/so sánh; phép tính deterministic, kiểm tra mẫu số và điều kiện so sánh | Tránh bịa số |
| BR-11 | Câu hỏi mơ hồ/thiếu dữ liệu/ngoài phạm vi phải hỏi lại hoặc từ chối có lý do; không biến kết quả chưa duyệt thành câu trả lời chính thức | Safe failure |
| BR-12 | Trả lời văn bản dựa trên evidence đã được truy xuất; nếu nguồn không nêu nguyên nhân thì nói không đủ bằng chứng, không suy diễn nhân quả | Trả lời có căn cứ |
| BR-13 | Workspace isolation, phân quyền và audit. Nhà cung cấp định danh xác thực actor; EDI quản lý membership, vai trò và quyền tài liệu. Kiểm tra quyền khi truy vấn và mở nguồn; không gửi dữ liệu ra ngoài trái chính sách | Bảo mật |
| BR-14 | Hệ thống có khả năng mở rộng sang schema/vertical mới qua catalog, parser adapters và rules; không hard-code tên công ty | Tổng quát hóa |
| BR-15 | Trích xuất on-demand ngoài catalog chỉ hiển thị ứng viên có nguồn, trạng thái chưa xác minh; nếu muốn dùng chính thức cần mở rộng catalog có version và review | Linh hoạt có kiểm soát |

### 7.1 Quy tắc ưu tiên nguồn

Không tự chọn giữa báo cáo kiểm toán, báo cáo khác kỳ hoặc báo cáo lập lại chỉ bằng thời điểm upload. Reviewer xác nhận tài liệu và phiên bản fact hiệu lực. Các giá trị so sánh được trình bày lại có thể khác bản đã công bố trước đó; hệ thống lưu cả hai, gắn nguồn và lý do chọn. Nếu xung đột chưa giải quyết, truy vấn chính thức bị chặn cho semantic key liên quan.

### 7.2 Kiểm tra cân đối

Chỉ kiểm tra khi tổng tài sản, nợ phải trả, vốn chủ sở hữu thuộc cùng entity, regime, currency, scope, ngày quan sát và cùng phiên bản báo cáo. Dùng tolerance theo độ làm tròn của đơn vị trình bày được ghi nhận; nếu chưa xác định được, gửi review. Cân đối đúng không chứng minh OCR hoặc từng dòng đúng; không tự sửa một số bằng cách lấy số còn lại.

## 8. Business outcomes và cách xác thực

| Chỉ số | Định nghĩa / phương pháp | Mục tiêu pilot đề xuất |
|---|---|---|
| Thời gian xử lý | Median thời gian người dùng từ mở file đến số liệu được duyệt trên cùng bộ báo cáo | Giảm ≥30% so với thao tác thủ công |
| Tính đúng | So sánh candidate/fact/answer với ground truth độc lập | Theo release gates của PRD |
| Tính truy vết | Tỷ lệ kết quả số liệu chính thức có evidence mở được | 100% |
| Tỷ lệ sửa tay | Tỷ lệ target slot đủ dữ liệu cần nhập/sửa thủ công trước khi duyệt | ≤30% trên PDF text/XLSX thuộc phạm vi |
| Tính linh hoạt | Hiệu năng trên công ty/layout chưa thấy khi phát triển | Đo trên holdout tách theo công ty |

Mục tiêu thời gian và sửa tay là giả thuyết. Đo pilot trên cùng tập tài liệu, cùng định nghĩa hoàn thành; ghi cả thời gian review và xử lý lỗi. Không coi thời gian model chạy là toàn bộ thời gian nghiệp vụ.

## 9. Rủi ro và phụ thuộc

| Rủi ro | Biện pháp |
|---|---|
| Không có người duyệt chuyên môn | Chỉ demo trên tài liệu công khai, ground truth được kiểm tra; không claim production-ready |
| OCR lỗi, cột bị lệch, đơn vị xuất hiện ở trang trước | Giữ layout, evidence context; review; đo riêng scan |
| Tài liệu lạ ngoài phạm vi | Classification + unsupported, không ép schema |
| Thiếu căn cứ về quyền sử dụng dataset | Manifest nguồn/license, không tái phân phối nếu chưa rõ |
| Chi phí LLM và latency | Local-first, cache theo version/ACL, giới hạn truy vấn và ghi metrics |
| Số liệu tài chính bị lộ | Chính sách dữ liệu, quyền theo workspace, không log raw content, review bảo mật |
| Nhầm bản báo cáo hay kỳ | Semantic key + version provenance + reviewer |
| Scope creep thành chatbot mọi nghiệp vụ | MVP gates trước khi thêm vertical |

## 10. Các quyết định cần chủ dự án xác nhận

- Persona và khách hàng thử nghiệm cụ thể; mục tiêu portfolio/nghiên cứu hay pilot doanh nghiệp.
- Catalog 5 chỉ tiêu và những trường metadata bắt buộc.
- Phạm vi báo cáo, đặc biệt scan, XLSX công thức và các regime khác.
- Người duyệt, nguồn dữ liệu hợp lệ, yêu cầu bảo mật, thời hạn lưu giữ. M0 dùng định danh phát triển chỉ trên loopback. OIDC doanh nghiệp và đồng bộ nhóm chờ pilot cụ thể.
- Chỉ tiêu tiết kiệm thời gian, tiêu chí chấp nhận sai số và chi phí.

Chưa có thông tin khảo sát doanh nghiệp, source code hiện tại hoặc tài liệu thật của khách hàng. BRD này là baseline để review, không phải xác nhận rằng các nghiệp vụ đã được kiểm chứng.
