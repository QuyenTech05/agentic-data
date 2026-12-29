# 02 · Kiến trúc và tổ chức codebase

[Điểm bắt đầu](../START-HERE.md) · [Hợp đồng API](05-INTERFACES.md)

## Kiến trúc MVP đã chốt

Một backend Python 3.12 dùng FastAPI, SQLAlchemy và Alembic. Frontend Next.js dùng TypeScript, Tailwind CSS và shadcn/ui. Xác thực nội bộ bằng email và mật khẩu. Docker Compose chạy môi trường local với PostgreSQL, pgvector, MinIO tương thích S3, frontend, API và worker.

Cả bốn phòng dùng chung một ReAct Agent Level 2. LangGraph điều phối, LangChain tích hợp tool và model. Backend chọn nhà cung cấp LLM, model, nhiệt độ, timeout và thông tin xác thực qua biến môi trường, dùng `.env` ở local. Từ M0, theo dõi token, chi phí, độ trễ và lịch sử gọi tool. Xem [ADR-001 về kiến trúc, phiên bản và Langfuse Cloud](../../docs/decisions/001-mvp.md).

~~~mermaid
flowchart TD
    U[Next.js] --> API[FastAPI và phiên đăng nhập]
    API --> C[Chat]
    C --> A[ReAct Level 2 và middleware]
    A --> T[Tool]
    A --> M[Bộ nhớ theo hội thoại và tài khoản]
    A --> L[LLM qua LangChain]
    T --> S[Service đọc và phân tích]
    API --> S
    API --> W[Service upload và vòng đời]
    S --> P[Policy Engine]
    W --> P
    M --> P
    S --> R[Repository]
    W --> R
    M --> R
    R --> DB[(PostgreSQL và pgvector)]
    R --> FS[MinIO]
    API -.-> O[Đo lường và lọc dữ liệu]
    A -.-> O
    T -.-> O
    O -.-> LF[Langfuse Cloud]
    V[Phiên bản prompt, bộ eval và kết quả] -.-> LF
~~~

## Phân công code

Các module bên dưới tính từ `src/`, trừ đường dẫn chỉ rõ ở gốc. Đặt code cạnh nghiệp vụ. Chỉ tạo module khi nó có chức năng và test tương ứng.

| Module | Trách nhiệm | Không đặt ở đây |
|---|---|---|
| main.py, `config/` ở gốc | Khởi tạo dependency, cấu hình môi trường, chọn adapter | Prompt hay quyền từng cột |
| api/, auth/ | Route, schema HTTP, xác thực, nạp Actor | SQL và công thức KPI |
| guardrails/ | Quy tắc upload, role, trường, JOIN, chỉ số, ownership | Gọi model |
| ingestion/ | Parser XLSX/CSV/DOCX, scan, review, publish | Cho phép người duyệt bỏ qua quy tắc cấm |
| datasets/ | Catalog, kỳ nghiệp vụ, schema được phép, gỡ và khôi phục | Prompt |
| analytics/ | Xác thực kế hoạch truy vấn, phép tổng hợp, KPI | Nhận SQL tùy ý |
| knowledge/ | Chunk, lập chỉ mục, lọc quyền, trích nguồn | Trả raw chunk chưa kiểm quyền |
| exports/ | Tạo file mới, tra nguồn phụ thuộc và kiểm tra lại khi tải | Cấp link cố định tới kho file |
| agents/, workflows/ | Khởi tạo Agent, điều phối vòng lặp và trạng thái | Truy vấn DB trực tiếp hoặc tự cấp quyền |
| prompts/, tools/ | Mẫu prompt đang dùng, registry và adapter gọi service | Quyết định quyền dựa trên nội dung prompt |
| memory/ | Lưu và truy xuất bộ nhớ theo chủ thể, kiểm tra tham chiếu | Dùng chung ngữ cảnh giữa đồng nghiệp |
| database/, storage/ | Kết nối, giao dịch, adapter file | Quyết định quyền bằng tên file |
| audit/, jobs/ | Ghi sự kiện, lập chỉ mục, xóa tới hạn, retry | Lưu nguyên prompt, CCCD hoặc lương vào log |

Đường dẫn từ gốc dự án gồm `frontend/`, `migrations/` cho Alembic, `tests/` cho kiểm thử và `evals/` cho đánh giá Agent. Dữ liệu giả của bộ 90 ca nằm tại `evals/evals/fixtures/`. Giữ bí mật, file upload và bản xuất thật ngoài kho mã nguồn.

## Bộ nhớ và quyền truy xuất

| Loại | Phạm vi | Dữ liệu đề xuất |
|---|---|---|
| Ngắn hạn | `user_id` và `conversation_id` | Kỳ đang xét, bộ lọc được phép và `result_id` để tiếp tục kết quả ở lượt sau |
| Dài hạn | `user_id` xuyên phiên | Tùy chọn ổn định như định dạng xuất hoặc kiểu biểu đồ. Yêu cầu hiện tại được ưu tiên |

Lưu hai phạm vi trong PostgreSQL. Backend kiểm tra tài khoản, quyền hiện hành và trạng thái nguồn trước khi đưa ngữ cảnh vào model. Hội thoại mới bắt đầu với trạng thái ngắn hạn riêng. Chỉ giữ tùy chọn dài hạn đã được phép, loại trừ quyền truy cập, dữ liệu hồ sơ, số liệu lương và kết quả thô. Khi nguồn bị gỡ, thu hồi ngay các tham chiếu phụ thuộc trong hội thoại và bản lưu trạng thái. Sau khi khôi phục, kiểm tra lại quyền và tạo kết quả mới.

## Quy tắc phụ thuộc

- Route và tool gọi chung service. Service áp dụng policy rồi gọi repository với phạm vi đã được kiểm tra. Không để route gọi Agent chỉ để lọc bảng.
- Ví dụ `src/tools/export.py` và route xuất file cùng gọi `ExportService.create(actor, result_id, format)`. Kiểm tra quyền tải ở `ExportService.download` ngay cả khi tạo file đã thành công.
- Tách Actor do backend tạo khỏi state hội thoại. Chỉ dùng ID kết quả trong state khi có thể. Không chuyển HTTP request, ORM entity hoặc credential cho model.
- Giữ model, đồng hồ, kho file và vector store sau interface thay thế được để test offline. Không buộc dịch vụ dữ liệu phụ thuộc khóa LLM.
- Policy Engine trả quyết định có cấu trúc, ví dụ `allowed, visible_fields, allowed_operations, reason_code, policy_version`. Không suy quyền từ prompt.

## Mô hình lưu trữ logic đề xuất

| Thực thể | Trường và ràng buộc cần giữ |
|---|---|
| users | user_id, email, password_hash, department, role, active. Một kiểu role ứng với một phòng |
| documents | document_id, dataset_type, department, uploaded_by, original_name, storage_key, sha256, status, uploaded_at, published_at, data_from, data_to, deleted_at, generation |
| upload_requests | user_id, idempotency_key, fingerprint, document_id, status. Duy nhất theo user và key |
| review_decisions | document_id, sha256, field, decision, actor_id, reviewed_at, policy_version. actor_id phải là uploaded_by. Mỗi quyết định gắn đúng file và cột |
| dataset_rows | Bảng định kiểu theo loại file hoặc vùng staging có schema kiểm tra. Mỗi dòng gắn document_id, sheet, row_number và khóa nghiệp vụ |
| document_chunks | chunk_id, document_id, generation, section, position, scope, index_state. Không sao chép ACL cũ làm căn cứ duy nhất |
| results, result_sources | result_id, user_id, thao tác, trường, thời hạn. Mỗi kết quả liên kết đủ document_id và generation đã dùng |
| exports | export_id, owner_id, result_id, storage_key, format, status, expires_at |
| audit_events | event_id, request_id, actor_id, action, target_id, decision, reason_code, occurred_at |
| jobs | loại tác vụ, nguồn, generation, hạn chạy, số lần thử, trạng thái, lỗi đã lọc |

Khi công bố, PostgreSQL phải bảo đảm tối đa một dòng `PUBLISHED` cho mỗi bộ `(department, dataset_type, data_from, data_to, sha256)`. Đề xuất dùng chỉ mục duy nhất có điều kiện. Xử lý xung đột ở bước ghi kể cả khi đã kiểm tra trước. Xem [vòng đời và chống trùng](03-PIPELINE.md).

Khóa nghiệp vụ có thể lặp giữa các file lịch sử. Không đặt UNIQUE toàn cục trên mã nhân viên hoặc giao dịch ở bảng dữ liệu thô. Dùng khóa theo tài liệu và vị trí dòng, sau đó phát hiện trùng theo nghiệp vụ lúc phân tích.

## Các lỗi cần chủ động xử lý

- PostgreSQL không tự hoàn tác ghi file hay index bên ngoài. Chuẩn bị dữ liệu riêng, chỉ mở truy cập sau khi kiểm tra hoàn tất. Nếu lỗi, giữ trạng thái chưa công bố và dọn phần dư.
- Ghi thay đổi trạng thái và yêu cầu chạy job trong cùng giao dịch DB. Worker kiểm tra trạng thái và generation trước khi ghi. Job cũ không được hồi sinh file đã gỡ.
- Kết quả chat, cache, biểu đồ và export đều phải biết nguồn phụ thuộc. Kiểm tra quyền, trạng thái và generation mỗi lần phục vụ lại. Không dùng URL công khai lâu dài.
- Nếu không xác định được phạm vi quyền hoặc service policy lỗi, dừng thao tác. Trả lỗi tối thiểu kèm request_id để điều tra.
