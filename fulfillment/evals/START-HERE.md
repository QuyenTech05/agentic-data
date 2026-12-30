# Bắt đầu xây dựng Agentic Data

Bản demo đầu tiên giúp Vận hành lấy báo cáo tăng ca từ hai file Nhân sự. Bảng xem, chat và file xuất áp dụng cùng một chính sách quyền. Chính tài khoản đã upload tự duyệt từng cột mới và chịu trách nhiệm về nội dung.

## Dùng bộ tài liệu

1. Đọc [quy tắc dự án](../AGENTS.md) và [quyết định kiến trúc MVP](../docs/decisions/001-mvp.md). Tài liệu chính nằm trong `docs/docs/` tính từ gốc dự án.
2. Đối chiếu mã nguồn, migration và kiểm thử thực có với [lộ trình M0–M5](docs/07-IMPLEMENTATION.md). Khi bắt đầu triển khai, ưu tiên M0 và M1 với dữ liệu giả.
3. Dùng [bộ 90 ca chính thức](../evals/docs/examples/agent-cases.jsonl), [hướng dẫn bộ chấm](../evals/evals/README.md) và [bảng xem nhanh](../evals/evals/review.csv). Bộ 10 câu ở `docs/docs/examples/` chỉ minh họa E01–E10.

## Bản đồ tài liệu

| Đọc khi cần | Tài liệu |
|---|---|
| Hiểu sản phẩm, người dùng, phạm vi và màn hình | [01 · Yêu cầu nghiệp vụ và PRD](docs/01-PRODUCT.md) |
| Chọn module, ranh giới phụ thuộc và mô hình lưu trữ | [02 · Kiến trúc và codebase](docs/02-ARCHITECTURE.md) |
| Xử lý file, thời gian, phê duyệt, xóa | [03 · Pipeline và vòng đời](docs/03-PIPELINE.md) |
| Viết policy, schema, JOIN và chỉ số | [04 · Hợp đồng dữ liệu và quyền](docs/04-POLICY.md) |
| Nối API, Agent, middleware, RAG với service | [05 · API và tool](docs/05-INTERFACES.md) |
| Viết test hồi quy và đánh giá Agent | [06 · Kiểm thử và đánh giá](docs/06-TESTS.md) |
| Nhận nhiệm vụ, báo cáo tiến độ, tra cứu tài liệu | [07 · Kế hoạch cho Codex](docs/07-IMPLEMENTATION.md) |
| Tra nhiệm vụ từng tool và ví dụ quyền | [08 · Danh mục tool và policy](docs/08-TOOLS-AND-POLICIES.md) |

## Phạm vi quyết định

- **Đã chốt** gồm stack MVP, một ReAct Agent Level 2, hai cấp bộ nhớ, quyền tự duyệt của người upload và chặn công bố trùng. Theo dõi token, chi phí, độ trễ và lượt gọi tool từ M0. Quản lý phiên bản trong thư mục và Langfuse Cloud.
- **Đề xuất cho demo** gồm tên module, schema, ma trận quyền chi tiết, KPI, API và thứ tự các mốc. Xem [policy](docs/04-POLICY.md) trước khi áp dụng cho dữ liệu thật.
- **Bằng chứng triển khai** gồm lệnh đã chạy, kết quả và phần chưa kiểm chứng. Các endpoint và lệnh mục tiêu trong tài liệu mô tả công việc cần làm.
