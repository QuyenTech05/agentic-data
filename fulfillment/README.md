# Agentic Data

MVP nội bộ cho bốn phòng Nhân sự, Kế toán, Tài chính và Vận hành. Bản demo có 16 loại tài liệu, AI Agent Workspace, phân tích theo quyền, biểu đồ, truy xuất DOCX, xuất Excel/CSV và thu hồi quyền tải theo nguồn.

## Chạy demo

Cần Docker Compose, Node 22 và uv. Chạy từ thư mục dự án.

~~~sh
make setup
make dev
make seed-demo
~~~

Khi đổi cấu hình model, chỉ sửa nhóm `LLM_*` trong `.env` rồi chạy `make dev`. PostgreSQL giữ mật khẩu lúc tạo volume. Nếu migration báo `password authentication failed` sau khi sửa file, khôi phục `POSTGRES_PASSWORD` đã dùng lúc khởi tạo. MinIO yêu cầu `S3_ACCESS_KEY` từ 3 ký tự và `S3_SECRET_KEY` từ 8 ký tự. `DEMO_PASSWORD` cần ít nhất 12 ký tự khi seed và chỉ áp dụng cho tài khoản tạo mới. Giữ nguyên volume để bảo toàn dữ liệu.

Mở [giao diện local](http://localhost:3000). Dùng mật khẩu `DEMO_PASSWORD` trong `.env` với một trong năm tài khoản `hr-a@example.test`, `hr-b@example.test`, `accounting@example.test`, `finance@example.test`, `operations@example.test`. Lệnh seed dùng dữ liệu giả kỳ 11/2026 của bốn phòng và công bố qua API. Tài khoản demo và mật khẩu dùng chung dành cho môi trường local với dữ liệu giả.

Đăng nhập bằng tài khoản Vận hành. Ở mục **Báo cáo tăng ca**, chọn tháng 11/2026, kho `HN` và ngưỡng 30 giờ. Bảng phải trả `E04` 36 giờ và `E01` 32 giờ theo thứ tự đó. Nút tải Excel và CSV tạo file từ kết quả đã được cấp quyền. Dùng Nhân sự để xem quy trình upload, duyệt cột, tải file gốc và khôi phục.

`docker compose down` dừng dịch vụ và giữ volume dữ liệu. Compose chạy migration trước khi mở API. Lệnh `make dev` chờ API và web vượt qua kiểm tra sức khỏe trước khi kết thúc. Khi đổi cổng giao diện, chỉnh cả `WEB_PORT` và `APP_ORIGIN` trong `.env`. Giao diện OpenAPI xem được từ container API.

## Kiểm thử và phiên bản

Chạy `TEST_DATABASE_URL=<dsn> make check` với PostgreSQL có pgvector riêng cho kiểm thử. Tài khoản kết nối cần quyền tạo database tạm. Nếu thiếu DSN, pytest báo skip các ca cần PostgreSQL. `make eval-scorer` kiểm cấu trúc và bộ chấm của snapshot `mvp-v1` gồm E01–E90 và 29 fixture giả.

Mẫu prompt ban đầu có phiên bản `0.1.0`. Để đồng bộ prompt và bộ eval giả lên Langfuse Cloud, cấu hình `LANGFUSE_PROJECT_ID`, `LANGFUSE_SECRET_KEY` và `LANGFUSE_BASE_URL`, rồi chạy `make sync-langfuse`. Lệnh in ID Cloud, phiên bản prompt và mã kiểm tra của snapshot. Bộ chấm giữ đáp án tách khỏi đầu vào model. Mẫu fixture và kết quả ứng dụng chứa dữ liệu nội bộ được lưu tại chỗ.

Trace báo cáo và xuất file lưu trong PostgreSQL. Worker gửi qua OTLP khi có cấu hình Cloud. Trace có ID yêu cầu, loại thao tác, thời gian, thứ tự và kết quả quyền. Cấu trúc generation có token, chi phí USD và nguồn giá. Các số liệu generation hiện được kiểm tra bằng lượt mô phỏng.

## Phạm vi triển khai hiện tại

- API upload hỗ trợ 16 loại tài liệu theo phòng với XLSX một sheet, CSV UTF-8 hoặc DOCX văn bản và bảng, tối đa 5 MiB và 10.000 dòng. Các workbook có cấu trúc ngoài mẫu được chặn. Quyền đọc cột theo hợp đồng dưới `config/fields.csv`.
- Báo cáo tăng ca nhận tháng và mã kho. Mỗi nguồn HR01, HR02 phải bao phủ cả tháng. Nếu có nhiều bản phù hợp, chọn nguồn theo mã tài liệu, kỳ và thời điểm tải lên. Báo cáo và bản xuất chỉ tính ca trong tháng tại kho đã chọn. Bấm tên nguồn để xem các cột được phép.
- Bộ lọc tài liệu dùng phòng ban, loại và khoảng ngày nghiệp vụ. Thời điểm tải lên hiển thị theo giờ Việt Nam. Link tải gốc gắn với lần công bố. Sau khi khôi phục, lấy link mới từ danh sách tài liệu.
- Khi nâng cấp, Compose chạy migration `0005_overtime_period` để lưu tháng cho kết quả cũ. Client tải file gốc cần dùng `original_url` trong catalog. Link thiếu phiên bản sẽ hết hiệu lực. File HR02 cũ chứa cột riêng tư của HR01 sẽ bị ẩn khỏi khai thác. Dữ liệu gốc vẫn được giữ.

## Agent và đánh giá

Chọn câu hỏi mẫu trong Workspace, bấm **Gửi câu hỏi**. Đổi **Định dạng mặc định** để lưu tùy chọn cho tài khoản. **Hội thoại mới** tạo phiên riêng. Mỗi lượt dùng quyền hiện hành và kiểm tra phiên bản nguồn. Chế độ offline chạy theo mẫu tiếng Việt và không gửi câu hỏi ra ngoài.

Đặt `LLM_PROVIDER=openai` hoặc `openai-compatible`, `LLM_MODEL`, `LLM_API_KEY` và `LLM_BASE_URL` nếu dùng endpoint tương thích. Khởi động lại bằng `make dev`. Với live, nhà cung cấp nhận câu hỏi và có thể nhận schema được phép. Chỉ dùng dữ liệu giả đã duyệt. Đơn giá tùy chọn bằng USD cho một triệu token qua `LLM_INPUT_USD_PER_MILLION` và `LLM_OUTPUT_USD_PER_MILLION`. Giá thiếu được ghi là chưa xác định.

Dùng PostgreSQL có pgvector riêng, tài khoản có quyền tạo DB. Đặt `TEST_DATABASE_URL` dạng `postgresql+psycopg://...` rồi chạy `make check`, `make eval-offline` hoặc `make eval-live`. Mỗi lượt tạo DB tạm, lưu kết quả trong `versions/eval-results/` và không tự gửi báo cáo lên Cloud. Với Playwright và Chromium đã cài, chạy `node tests/chat-browser.cjs` sau seed, truyền `DEMO_PASSWORD`, `APP_ORIGIN` và nếu cần `CHROME_PATH` qua biến môi trường.

Xem [báo cáo M3–M5](docs/IMPLEMENTATION-M3-M5.md) để biết phạm vi câu hỏi, kết quả, cấu hình Langfuse và giới hạn.
