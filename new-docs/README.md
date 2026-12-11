# Enterprise Document Intelligence (EDI) — Pre-development documentation

**Phiên bản:** 0.1.0 · Draft for review\
**Ngày:** 2026-12-11\
**Trạng thái:** M0 đã chốt phạm vi và review repository. Yêu cầu MVP và benchmark vẫn cần xác nhận theo milestone.\
**Phạm vi:** Financial Document Intelligence (FDI) là vertical đầu tiên; EDI là kiến trúc sản phẩm dài hạn.

## 1. Mục tiêu

Xây dựng hệ thống NLP/Document AI giúp doanh nghiệp biến tài liệu không đồng nhất thành dữ liệu có thể truy vấn, tính toán, kiểm tra và truy ngược về bằng chứng gốc. Không xây chatbot PDF chung chung và không viết parser riêng cho từng mã công ty.

MVP tập trung vào báo cáo tài chính tiếng Việt của doanh nghiệp phi tài chính. Hệ thống nhập tài liệu, hiểu cấu trúc bảng/văn bản, đề xuất số liệu chuẩn hóa, hỗ trợ người duyệt và trả lời câu hỏi tự nhiên bằng SQL/RAG có kiểm chứng.

## 2. Thứ tự đọc

| Tài liệu | Nội dung | Ai cần đọc |
|---|---|---|
| [01-BRD.md](docs/01-BRD.md) | Bài toán, quy trình nghiệp vụ, business rules, phạm vi | Product, domain reviewer, BA |
| [02-PRD.md](docs/02-PRD.md) | Sản phẩm, tính năng, user stories, acceptance criteria, MVP gates | Product, dev, QA |
| [03-HLD.md](docs/03-HLD.md) | Kiến trúc, thành phần, data model, API, bảo mật, quyết định thiết kế | Tech lead, coding agent |
| [04-PIPELINE.md](docs/04-PIPELINE.md) | Ingestion, extraction, review, query, verification, evaluation | NLP/ML, backend, QA |

BRD xác định **vì sao và luật nghiệp vụ**; PRD xác định **làm gì và nghiệm thu ra sao**; HLD xác định **kiến trúc**; Pipeline mô tả **luồng xử lý và thuật toán ở mức triển khai**. Khi có mâu thuẫn, không tự suy diễn: cập nhật tài liệu nguồn và traceability trước khi đổi code.

Kế hoạch đã duyệt: [Milestone M0](docs/05-M0-FOUNDATION-REVIEW.md) · [ADRs](docs/adr/) · [M1 Document Core](docs/M1-DOCUMENT-CORE.md).

## 3. Quyết định thiết kế đề xuất (ADR-lite)

| ID | Quyết định | Lý do | Trạng thái |
|---|---|---|---|
| D-01 | MVP giới hạn báo cáo tài chính VAS phi tài chính, năm tài chính 2023–2025, tiền tệ VND | Kiểm soát độ phức tạp và có dữ liệu công khai để đánh giá | Proposed |
| D-02 | Tách document model tổng quát và financial domain adapter | Mở rộng vertical mà không viết lại core | Proposed |
| D-03 | PDF có text, XLSX và CSV mẫu là đầu vào ưu tiên; PDF scan có OCR + review bắt buộc | Giữ phạm vi khả thi, không giả định OCR hoàn hảo | Proposed |
| D-04 | Schema-on-write cho 5 chỉ tiêu; schema-on-read cho truy vấn phát sinh, chỉ hiển thị ứng viên chưa duyệt nếu có nguồn | Linh hoạt nhưng không biến kết quả tạm thành dữ liệu chính thức | Proposed |
| D-05 | Human-in-the-loop: mọi số liệu MVP phải được duyệt trước khi dùng trong câu trả lời số liệu chính thức | Ưu tiên kiểm soát sai số | Proposed |
| D-06 | LLM hiểu ngôn ngữ/đề xuất ánh xạ; số đọc từ evidence và phép tính bằng code/SQL xác định | Tránh LLM tự sinh số hoặc SQL không kiểm soát | Proposed |
| D-07 | Modular monolith + DB worker; PostgreSQL/pgvector; lưu file riêng; không microservices/multi-agent ở MVP | Đơn giản để phát triển và kiểm thử | Proposed |
| D-08 | UI Streamlit MVP + FastAPI; triển khai local bằng Docker Compose | Tập trung vào chất lượng NLP và quy trình duyệt | Proposed |
| D-09 | Model/embedding/OCR chạy local mặc định cho tài liệu không công khai; API ngoài chỉ được bật theo chính sách dữ liệu | Tránh gửi tài liệu nhạy cảm ra ngoài vô điều kiện | Proposed |

Năm chỉ tiêu được đề xuất mới trong bộ docs (chưa xác nhận đúng với 5 chỉ tiêu của code cũ): doanh thu thuần, lợi nhuận sau thuế toàn doanh nghiệp/nhóm, tổng tài sản, tổng nợ phải trả, vốn chủ sở hữu. Mọi mốc số liệu, ngưỡng KPI và giới hạn kỹ thuật trong tài liệu là mục tiêu thử nghiệm ban đầu, không phải cam kết đã đạt.

## 4. Không mặc định

- Không giả định tài liệu bất kỳ có thể được hiểu đúng; phân loại unsupported hoặc yêu cầu review khi thiếu bằng chứng.
- Không giả định mọi chuẩn kế toán, báo cáo ngân hàng, IFRS hoặc biểu mẫu năm 2026 trở đi đã được hỗ trợ.
- Không coi việc OCR/parse thành công, LLM tự báo confidence cao hoặc cân đối kế toán đúng là chứng minh mọi ô đúng.
- Không tự cấp quyền truy cập dữ liệu hoặc gửi tài liệu ra model provider.
- Không coi dataset công khai là tự động có quyền tái phân phối hoặc sử dụng thương mại.

## 5. Definition of Ready (trước khi bắt đầu build)

- [ ] Xác nhận MVP, persona và 5 chỉ tiêu (D-01–D-05).
- [x] Chủ dự án tự duyệt nghiệp vụ tài chính M0 và xác nhận ngữ nghĩa catalog cùng ground truth tổng hợp ngày 2026-12-12. [Biên bản M0](docs/M0-FINAL-REVIEW.md#exit-checklist).
- [ ] Chốt quy tắc nguồn, phạm vi, đơn vị, số âm, phiên bản báo cáo và tiêu chí từ chối.
- [ ] Kiểm tra repository cũ nếu có: schema, parser, test, giấy phép, migration và reusable components. Không xóa/viết lại trước khi review.
- [ ] M0: xác nhận catalog, chính sách phân quyền local và ground truth tổng hợp độc lập.
- [ ] Trước tinh chỉnh parser: xác minh quyền sử dụng ít nhất 30 báo cáo, tách theo công ty và khóa holdout.
- [ ] Trước chấm holdout M5: khóa phiên bản pipeline và cấu hình chấm.
- [ ] Chốt môi trường phần cứng, model/provider và chính sách dữ liệu.
- [ ] Chốt acceptance gates của PRD; đặt mục tiêu có thể đo, không hạ ngưỡng sau khi nhìn test.
- [ ] Tạo backlog theo thứ tự milestone ở PRD; có ít nhất một test nghiệp vụ cho mỗi rule bắt buộc.

## 6. Quy tắc cho coding agent

1. Đọc bốn tài liệu trước khi triển khai; coi các ID `BR-*`, `FR-*`, `NFR-*`, `AC-*` là hợp đồng công việc.
2. M0 chỉ kiểm thử hợp đồng bằng fixture tổng hợp. M1 nạp tài liệu, M2 duyệt và công bố, M3 tra cứu có cấu trúc.
3. Ưu tiên dữ liệu deterministic, typed schema, testable interfaces, migrations và tài liệu lỗi. Không hard-code doanh nghiệp, đường dẫn PDF hoặc tên sheet thực tế.
4. Nếu một requirement chưa rõ: ghi giả định trong issue/ADR; không lặng lẽ mở rộng scope hoặc làm yếu validation.
5. Không đưa dữ liệu bí mật, khóa API, tài liệu bị hạn chế hoặc ground truth holdout vào source control.
6. Mỗi PR ghi ID yêu cầu liên quan, test đã chạy, known limitations và ảnh hưởng schema/API.

## 7. Tài liệu tiếp theo (sau khi chốt bộ này)

Có thể tách thêm LLD, OpenAPI, migrations, annotation guideline, threat model, test plan chi tiết và ADR chính thức khi bắt đầu từng milestone. Chưa cần viết tất cả thành tài liệu độc lập ở giai đoạn brainstorming; các yêu cầu tối thiểu đã được mô tả trong bốn tài liệu hiện tại.
