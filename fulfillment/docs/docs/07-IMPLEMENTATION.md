# 07 · Kế hoạch triển khai cho Codex

[Điểm bắt đầu](../START-HERE.md) · [Test ID](06-TESTS.md) · [Danh mục tool](08-TOOLS-AND-POLICIES.md)

Áp dụng [kiến trúc MVP](02-ARCHITECTURE.md) và [quy ước phiên bản, theo dõi từ M0](../../docs/decisions/001-mvp.md). Các mốc dưới đây là tiêu chí bàn giao.

## Quy trình mỗi phiên

1. Đọc AGENTS.md, kiểm tra hướng dẫn cục bộ, git status, tài liệu, migration, entrypoint và lệnh test thực có. Xác định phần đã có và phần còn thiếu bằng file và test.
2. Chọn phần nhỏ nhất có thể nghiệm thu từ đầu đến cuối. Viết ca thành công và từ chối trước, sau đó nối policy, service, API, UI và tool khi cần.
3. Giữ nguyên dữ liệu người dùng và các thay đổi ngoài phạm vi. Dùng DB test riêng. Chạy migration thuận và kiểm tra khả năng khôi phục trên môi trường test.
4. Chạy lệnh kiểm thử phù hợp. Ghi số ca, lỗi và phần bỏ qua. Nếu thiếu model, vẫn chạy unit, integration và Agent giả lập, đánh dấu rõ phần chưa chạy thật.
5. Cập nhật README, ví dụ cấu hình, tài liệu contract và test khi hành vi đổi. Quyết định thay đổi quyền đã chốt phải được chủ dự án xác nhận.

## Mốc và tiêu chí dừng

| Mốc | Việc phải xây dựng | Bằng chứng bàn giao |
|---|---|---|
| M0 · Nền tảng | Docker Compose, FastAPI, Next.js, PostgreSQL và pgvector, Alembic, MinIO, đăng nhập email và mật khẩu, policy, audit, phiên bản và Langfuse Cloud | T01 và T14 ở mức service. Phân biệt hai tài khoản HR và đủ bốn role. Đo token, chi phí, độ trễ và lịch sử gọi tool bằng lượt giả lập, kiểm tra lọc dữ liệu và đồng bộ |
| M1 · File HR đầu tiên | Upload HR01/02, kiểm định, người upload tự duyệt từng cột, chặn công bố trùng, catalog, preview, tải gốc, ownership, thùng rác và job dọn | Chạy fixture overtime tới xem trực tiếp. T02–T06, T11–T14, T16 trên phần đã xây |
| M2 · Phân tích và export | Lọc kỳ, JOIN, tổng hợp, truy nguồn, xuất Excel/CSV, thu hồi kết quả khi gỡ nguồn | API và UI trả E04, E01 đúng số giờ. T07, T08, T11, T12. Không cần model cho mốc này |
| M3 · ReAct Level 2 | Một Agent với LangGraph và LangChain, chat tiếng Việt, hai cấp bộ nhớ, registry theo role, ba middleware, tool thời gian, bảng và xuất file | Agent đạt E01–E04, E07, E71, E80, E90. Chạy lại T01, T05, T07, T08, T12, T14 và T15 qua chat |
| M4 · Đủ 16 loại file | Các bảng còn lại, DOCX RAG, biểu đồ, đối soát và KPI đã có công thức | Đủ mẫu 4 phòng qua pipeline. T02–T10, T12, T16 và E05–E06, E08–E10. Giữ tool chưa đủ quy tắc ở trạng thái tắt |
| M5 · Nghiệm thu | Chạy bộ kiểm thử, cạnh tranh upload, restore/purge, quyền trên mọi đường truy cập, hướng dẫn chạy local và demo | Báo cáo T01–T16 và toàn bộ E01–E90. Đối chiếu phiên bản local với Langfuse Cloud. Tách kết quả thật và giả lập. Liệt kê giới hạn và mọi ca chưa đạt |

## Kiểm tra bộ đánh giá hiện có

Từ gốc dự án, chạy `python3 evals/evals/evaluate.py validate` để kiểm tra cấu trúc và `python3 evals/evals/evaluate.py self-test` để thử bộ chấm bằng dữ liệu giả. Đánh giá Agent cần adapter thu kết quả thực theo [hướng dẫn](../../evals/evals/README.md).

## Lệnh mục tiêu cho repo mới

Tạo hoặc ánh xạ sang lệnh hiện hữu. Không đưa các lệnh dưới đây vào báo cáo dưới dạng đã chạy khi chưa có log.

| Lệnh đề xuất | Kết quả cần có |
|---|---|
| `make setup` | Cài dependency theo lockfile, xác nhận cấu hình tối thiểu |
| `make migrate` | Áp migration trên DB đã chỉ định, không xóa dữ liệu |
| `make seed-demo` | Tạo tài khoản và file giả có seed cố định trên môi trường demo |
| `make dev` | Chạy API, giao diện và worker cần thiết. Ghi rõ địa chỉ và cách dừng |
| `make check` | Lint, type-check, unit, integration và security test với DB riêng |
| `make eval-offline` | Chạy E01–E90 bằng model giả lập và lưu kết quả theo phiên bản |
| `make eval-live` | Chạy lại tập câu hỏi bằng model thật trên dữ liệu giả khi đã cấu hình |

## Prompt tiếp tục sau M1

> Đọc AGENTS.md và kế hoạch 07. Kiểm tra bằng chứng của mốc trước rồi chọn mốc đầu tiên chưa đạt. Hoàn thành luồng còn thiếu, bổ sung test hồi quy và chạy kiểm tra. Dùng mã BR/T/E trong báo cáo. Không tự bật quyền hoặc chỉ số chưa được định nghĩa. Ghi rõ phần nào dựa trên dữ liệu giả.

## Tài liệu tham chiếu

- [LangChain Tools](https://docs.langchain.com/oss/python/langchain/tools) và [middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom) cho tool mỏng, runtime context và hook.
- [ReAct template](https://github.com/langchain-ai/react-agent) và [cấu trúc FastAPI](https://fastapi.tiangolo.com/tutorial/bigger-applications/) cho ranh giới module.
- [LangChain Testing](https://docs.langchain.com/oss/python/langchain/test) và [Google Agents CLI](https://google.github.io/agents-cli/guide/project-structure/) cho tổ chức test và eval.
- [OWASP File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html), [Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) và tài liệu trong AGENTS.md cho các điểm kiểm tra.
