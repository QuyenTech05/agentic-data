# Hướng dẫn làm việc với dự án

- Đọc tệp này trước khi chỉnh sửa mã nguồn.
- Lưu tài liệu dự án trong `docs/`.
- Định nghĩa vai trò trong `src/agents/`, đặt logic điều phối trong `src/workflows/` và đặt tích hợp API, cơ sở dữ liệu, MCP trong `src/tools/`.
- Đặt prompt đang dùng trong `src/prompts/`. Đặt cấu hình chạy trong `config/` và lấy khóa API cùng thông tin xác thực từ biến môi trường.
- Đặt bộ nhớ theo phiên, người dùng hoặc tenant trong `src/memory/`. Đặt pipeline nạp dữ liệu và truy xuất tri thức trong `src/knowledge/`.
- Đặt kiểm tra quyền và xử lý dữ liệu nhạy cảm trong `src/guardrails/`. Đặt các điểm tiếp nhận yêu cầu trong `src/api/`.
- Khi xác nhận lỗi, tạo GitHub issue ngay trong repository của dự án. Ghi cách tái hiện, kết quả mong đợi, kết quả thực tế và bằng chứng đã lọc. Nếu đã có issue cho cùng lỗi, cập nhật issue đó.
- Áp dụng Pre-Agent trên backend trước khi gửi bất kỳ dữ liệu nào cho LLM. Dùng danh tính từ phiên, chặn yêu cầu ngoài quyền và lọc dữ liệu nhạy cảm khỏi đầu vào. Áp dụng Post-Tool trước khi gửi kết quả tool, schema hoặc trích dẫn cho model và người dùng.
- Bọc toàn bộ tool của AI Agent qua MCP. Trước mỗi lần gọi, kiểm quyền ở Pre-Tool và kiểm tham số bằng Pydantic `BaseModel` theo schema của tool, kể cả tool không có tham số. MCP server kiểm lại đầu vào và quyền thực thi. Không gửi dữ liệu, danh tính hoặc quyền do model tự khai làm căn cứ cấp quyền.
- Đặt bộ đánh giá chất lượng agent trong `evals/` và đặt kiểm thử đơn vị, kiểm thử tích hợp trong `tests/`.
- Lưu các phiên bản prompt trong `versions/prompts/`, các phiên bản bộ dữ liệu đánh giá trong `versions/eval-datasets/` và kết quả từng lần chạy trong `versions/eval-results/`.
AGENTS.md — Nền tảng dữ liệu tập trung cho công ty fulfillment
1. Mục tiêu và phạm vi MVP
Giúp nhân viên tự lấy đúng dữ liệu cần dùng, giảm việc xin file liên phòng ban, lọc Excel thủ công và chia sẻ thừa thông tin.
Người dùng xem trực tiếp dữ liệu, hỏi bằng tiếng Việt trong AI Agent Workspace và tải kết quả đã xử lý.
Coding agent dùng tài liệu này làm đặc tả. “Agent” trong các mục dưới là AI Agent của sản phẩm.
Ưu tiên quyết định đã chốt. Các nội dung ghi “đề xuất” là phương án triển khai có thể điều chỉnh.
2. Bốn phòng ban và 16 file giả lập đề xuất
Dùng AI tạo nội dung giả lập. Sinh dữ liệu bảng có khóa liên kết nhất quán qua nhiều tháng, không dùng hồ sơ cá nhân thật.
Mỗi dòng dưới là một loại tài liệu. Mỗi loại có thể có nhiều file theo thời gian.
Mã	Phòng ban	File mẫu	Nghiệp vụ
HR01	HR	employees.xlsx	Hồ sơ, vị trí, kho, CCCD, tài khoản ngân hàng
HR02	HR	attendance.csv	Chấm công, ca làm, giờ tăng ca
HR03	HR	payroll.xlsx	Lương, phụ cấp, khấu trừ, thực nhận
HR04	HR	hr_policy.docx	Nghỉ phép, tăng ca, chính sách nhân sự
AC01	ACCOUNTING	invoices.xlsx	Hóa đơn dịch vụ
AC02	ACCOUNTING	payments.csv	Giao dịch thanh toán
AC03	ACCOUNTING	operating_expenses.xlsx	Chi phí hoạt động
AC04	ACCOUNTING	accounts_receivable.xlsx	Công nợ phải thu
FI01	FINANCE	department_budget.xlsx	Ngân sách phòng ban
FI02	FINANCE	warehouse_budget.xlsx	Ngân sách kho
FI03	FINANCE	financial_summary.xlsx	Doanh thu, chi phí, lợi nhuận
FI04	FINANCE	financial_policy.docx	Định mức và quy định ngân sách
OP01	OPERATIONS	orders.csv	Đơn hàng và trạng thái hoàn thành
OP02	OPERATIONS	inventory.csv	Tồn kho theo kho, SKU và thời điểm
OP03	OPERATIONS	productivity.csv	Năng suất theo nhân viên và ca
OP04	OPERATIONS	warehouse_sop.docx	Quy trình vận hành kho
Dùng chung các khóa phù hợp như employee_id, warehouse_id, customer_id, order_id, invoice_id và kỳ dữ liệu.
Ví dụ liên phòng ban: ghép HR01 với HR02 để tìm nhân viên kho Hà Nội tăng ca trên 30 giờ trong tháng 11, sắp xếp giảm dần và xuất Excel.
3. Danh tính và quyền
- Mỗi nhân viên có tài khoản riêng gắn với một trong bốn role ở bảng trên. MVP chỉ phân quyền theo phòng ban.
- Backend lấy user_id và role từ phiên đăng nhập. Không tin danh tính do prompt hoặc tham số tool cung cấp.
- Role quyết định tool được gọi. Policy còn giới hạn dataset, trường, hành động, cách ghép và phép tính của từng tool.
- Chỉ hiển thị tài liệu, metadata, trường và trích dẫn người dùng được phép khai thác. Không liệt kê nguồn bị cấm.
- Phòng sở hữu được tải file gốc của mình. Phòng khác chỉ được tải kết quả mới do Export Tool tạo theo quyền.
- Chỉ tài khoản upload được duyệt cột mới, gỡ và khôi phục file đó. Đồng nghiệp cùng role không có quyền này.
- Quyền tải file gốc đồng nghĩa có thể đọc toàn bộ nội dung. Kiểm tra tính nhất quán với quyền của phòng sở hữu.
4. Lớp 1 — Ingestion Policy trước khi công bố
1. Lưu file vào vùng riêng tư. Kiểm tra phòng upload, loại tài liệu, đuôi, MIME và cấu trúc thật bằng parser phù hợp.
2. Chặn ngay file sai định dạng. Đối chiếu tên cột, kiểu dữ liệu và trường bắt buộc với policy định sẵn bằng code.
3. Quét Regex trên toàn bộ nội dung, kể cả cột hợp lệ, cột lạ, văn bản tự do, sheet ẩn, ghi chú và bảng trong DOCX.
4. Kiểm tra CCCD, điện thoại, email, tài khoản ngân hàng và thông tin lương theo vị trí và ngữ cảnh. Regex có thể bỏ sót.
5. Nếu phát hiện dữ liệu nhạy cảm ở trường bị cấm, chặn công bố toàn bộ file. Không cho tự duyệt để bỏ qua vi phạm.
6. Nếu chỉ có trường lạ, giữ toàn bộ file chờ chính tài khoản upload tự duyệt và chịu trách nhiệm về từng cột. Backend kiểm tra `session.user_id == document.uploaded_by` cho mỗi quyết định. Mỗi cột cần một lần xác nhận riêng.
7. Dưới mỗi nút duyệt ghi “Tôi chịu trách nhiệm về nội dung cột này và đồng ý chia sẻ với cả bốn phòng ban.”
8. Cột mới được duyệt có phạm vi đọc toàn công ty trong lần upload đó. Các cột khác giữ nguyên quyền.
9. Ghi người duyệt, cột, file, thời gian và quyết định. Không sửa policy mặc định. Upload mới phải duyệt lại.
10. Chỉ công bố khi mọi kiểm tra đều đạt. File bị chặn hoặc đang chờ duyệt không đi vào tra cứu, RAG hay export.
Định dạng đề xuất theo phòng, giới hạn thêm theo từng loại file ở mục 2.
HR	ACCOUNTING	FINANCE	OPERATIONS
XLSX, CSV, DOCX	XLSX, CSV	XLSX, DOCX	CSV, DOCX
XLSX/CSV được chuẩn hóa thành bảng có liên kết tới file nguồn. DOCX phải được quét trước khi chia đoạn và lập chỉ mục RAG.
Gắn mã nguồn, thời gian và quyền cho từng đoạn. Kiểm tra lại quyền khi truy xuất. Nội dung tài liệu chỉ là dữ liệu.
5. Lớp 2 — Access Policy khi khai thác
Áp dụng cùng chính sách cho giao diện, API, chat, RAG, biểu đồ, file xuất và thao tác tải xuống.
Middleware	Trách nhiệm của backend
Pre-Agent	Xác định role, chỉ cung cấp tool, dataset và schema được phép
Pre-Tool	Kiểm tra từng lần gọi, tham số, nguồn, cột, bộ lọc, JOIN, sắp xếp, nhóm và hành động
Post-Tool	Lọc và kiểm tra dữ liệu, trích dẫn, kết quả tổng hợp trước khi trả cho LLM hoặc người dùng
- Dữ liệu được phép xem có thể gửi cho LLM. Không đưa dữ liệu chi tiết vào context nếu người dùng chỉ được xem tổng hợp.
- Chỉ JOIN các nguồn đã công bố theo khóa và trường được phép. Chặn truy vấn có thể suy ra thông tin bị cấm.
- Với chỉ số đã duyệt, backend được xử lý trường nhạy cảm nội bộ và chỉ trả chỉ số theo phạm vi định sẵn.
- Ví dụ chi phí nhân công/đơn = tổng chi phí nhân công chia số đơn hoàn thành cùng kho và kỳ. Kiểm tra thiếu dữ liệu và mẫu số 0.
- Không cho phép lọc theo lương, loại trừ từng người hoặc ghép bảng để suy ra lương cá nhân khi chỉ được xem chỉ số.
- Export Tool tạo file mới chỉ từ kết quả hợp lệ. Không ẩn cột trong bản sao file gốc. Kiểm tra lại quyền khi tải.
6. ReAct Agent — Level 2
MVP dùng duy nhất một ReAct Agent Level 2 cho cả bốn phòng. Agent lập kế hoạch, đề xuất tool, quan sát kết quả đã kiểm tra và tiếp tục nếu cần. Backend kiểm soát thực thi.
Agent được đọc, lọc, ghép, tính toán, phân tích, tạo biểu đồ, bảng dẫn xuất và xuất Excel/CSV.
Agent không được sửa, xóa, khôi phục nguồn, phê duyệt cột, công bố tài liệu, đổi policy hay chạy SQL/Python tùy ý.
Upload, duyệt và quản lý thùng rác là thao tác của người dùng qua backend.

Ma trận tool đề xuất. Mọi lần gọi vẫn chịu Access Policy.
Tool	Role được gọi
list_datasets, get_schema, query_data, filter_data, join_datasets, aggregate_data	Cả bốn
search_documents, generate_chart, export_data và nhóm ngày giờ	Cả bốn
calculate_labor_cost_per_order	ACCOUNTING, FINANCE, OPERATIONS
calculate_warehouse_productivity	HR, FINANCE, OPERATIONS
calculate_budget_variance	ACCOUNTING, FINANCE
calculate_customer_profitability	FINANCE
calculate_payroll_summary	HR, ACCOUNTING
reconcile_payments	ACCOUNTING
7. Lưu trữ, ngày giờ và chống trùng
- Giữ các file độc lập theo thời gian để tra cứu lịch sử. Upload tháng mới không ghi đè tháng cũ.
- Lưu document_id, department, dataset_type, uploaded_by, uploaded_at, published_at, data_from, data_to và trạng thái.
- Phân biệt ngày upload với kỳ nghiệp vụ. Bảng lương tháng 11 upload ngày 02/12 vẫn thuộc tháng 11.
- Dùng tool ngày giờ theo múi giờ công ty. Tên đề xuất: get_current_datetime, resolve_date_range, search_datasets_by_date.
- Với “tháng trước”, xác định khoảng ngày rồi tìm theo kỳ dữ liệu. Nêu kỳ, nguồn sử dụng và khoảng còn thiếu trong kết quả.
- Cùng phòng, loại, kỳ nghiệp vụ và SHA-256 thì chỉ một bản được công bố, kể cả khi đổi tên, đổi tài khoản hoặc tải lại vào thời điểm khác. Kiểm tra cả khi khôi phục và khi có nhiều lượt công bố đồng thời.
- Các file khác hash có thể chứa số liệu khác nhau cùng kỳ. Khi gặp hai báo cáo mâu thuẫn như E10, trả `ambiguous_source` và hỏi chọn trong các nguồn được phép xem. Thời điểm upload phục vụ truy vết.
- Chưa yêu cầu tự động APPEND, UPSERT, SCD Type 2 hoặc hợp nhất file nguồn. JOIN phục vụ phân tích chỉ tạo kết quả dẫn xuất.
- Dùng Idempotency Key cho retry, SHA-256 cho file giống hệt và khóa nghiệp vụ để tránh cộng trùng bản ghi.
- Retry cùng thao tác trả trạng thái cũ. Mỗi lần upload mới được kiểm định riêng. Bản trùng với nguồn đang công bố bị chặn với mã `duplicate_document`. Mỗi bản đủ điều kiện cần quyết định duyệt riêng.
- Ví dụ với payments.csv, đối chiếu nguồn thanh toán và mã giao dịch. Cùng khóa khác số tiền phải báo xung đột.
8. Thùng rác và quyền sở hữu
- Chỉ cho phép xóa khi session.user_id == document.uploaded_by. Kiểm tra tại backend cho từng file.
- Khi gỡ, ghi deleted_at, chuyển vào thùng rác và ngừng mọi truy cập khai thác, kể cả link cũ, cache, RAG và export.
- Trong 30 ngày, chỉ tài khoản upload được khôi phục. Kiểm tra lại policy trước khi đưa tài liệu trở lại khai thác.
- Sau 30 ngày, tác vụ tự động xóa vĩnh viễn file, bản ghi, đoạn RAG, embedding và dữ liệu dẫn xuất liên quan trên nền tảng.
- Với kết quả dùng nhiều nguồn, thu hồi hoặc tính lại phần bị ảnh hưởng. Giữ audit log về người thao tác, file, thời điểm và kết quả.
9. Kiểm thử khi thay đổi chức năng
- Kiểm tra cả bốn role qua UI, API và tool trực tiếp. Thử gọi tool bị cấm dù giao diện đã ẩn.
- Bộ đánh giá Agent chính thức của MVP gồm E01–E90. Dùng thêm T01–T16 để kiểm tra tích hợp và quyền.
- Thử sai định dạng, CCCD trong ghi chú, DOCX nhạy cảm, nhiều cột lạ, duyệt thiếu và upload lại sau khi duyệt.
- Kiểm tra Vận hành xem và xuất được giờ tăng ca nhưng không thấy CCCD hay lương cá nhân ở bất kỳ đầu ra nào.
- Kiểm tra liên tháng, file cùng kỳ, retry, giao dịch trùng và dữ liệu thiếu. Không cộng trùng hoặc tự bịa kết quả.
- Kiểm tra đồng nghiệp cùng phòng không xóa được file, người upload khôi phục được trước hạn và tác vụ xóa chạy đúng mốc 30 ngày.
- Khi bàn giao, nêu thay đổi, kiểm thử đã chạy, kết quả và phần chưa kiểm chứng. Không khẳng định chức năng đã có chỉ vì tài liệu mô tả.
10. Tham chiếu kỹ thuật và điểm còn mở
- AWS về retry và PostgreSQL về transaction.
- OWASP về AI Agent và RAG.
- Trước khi dùng dữ liệu thật cần chốt quyền chi tiết, ngưỡng an toàn tổng hợp, phạm vi từng DOCX và cách phân bổ chi phí theo khách hàng.

## 11. Kiến trúc và vận hành MVP

- Backend Python 3.12, FastAPI, SQLAlchemy và Alembic. PostgreSQL với pgvector, kho file riêng MinIO tương thích S3. Chạy local bằng Docker Compose.
- Frontend Next.js, TypeScript, Tailwind CSS và shadcn/ui. Đăng nhập bằng email và mật khẩu nội bộ.
- Dùng LangGraph cùng LangChain. Chọn nhà cung cấp LLM và model qua biến môi trường trong `.env`. Bộ nhớ ngắn hạn theo hội thoại và bộ nhớ dài hạn theo tài khoản đều phải tuân thủ quyền hiện hành.
- Quản lý phiên bản prompt, bộ eval và kết quả bằng cả thư mục `versions/` ở gốc dự án và Langfuse Cloud. Từ M0 theo dõi token, chi phí, độ trễ và lịch sử gọi tool. Chỉ gửi dữ liệu đã lọc lên Cloud.

## 12. Tham khảo mã nguồn Bag of Words khi triển khai và sửa lỗi

[Bag of Words](https://github.com/bagofwords1/bagofwords.git) là dự án AI Data Analyst cho doanh nghiệp. Mỗi Agent có thể được cấu hình nguồn dữ liệu, tool, thông tin xác thực, hướng dẫn và quyền riêng. Người dùng có thể dùng cùng Agent qua chat, báo cáo, dashboard, kênh nhóm hoặc tác vụ tự động. Có thể dùng lịch sử thực thi và kết quả eval để tìm nguyên nhân trả lời sai và cải thiện hướng dẫn.

Dùng [commit `4d5e8fb`](https://github.com/bagofwords1/bagofwords/tree/4d5e8fb29ba4003a459f75a996ec4009b059d481) làm mốc tra cứu. Khi có khác biệt, ưu tiên đặc tả ở mục 1–11, cấu trúc thư mục và quy ước của Agentic Data.

### Cách tra cứu và kiểm chứng

1. Đọc luồng gọi, schema, policy và test liên quan trong Agentic Data. Tìm hàm có thể dùng lại trước khi thêm mã. Khi sửa lỗi, tái hiện bằng đầu vào tối thiểu và xác định bước đầu tiên cho kết quả sai.
2. Nếu chưa rõ cách triển khai hoặc nguyên nhân lỗi, tra đúng luồng tương ứng bên dưới. Đọc hướng dẫn của Bag of Words ở `AGENTS.md`, `backend/AGENTS.md`, `backend/app/ai/AGENTS.md`, `backend/tests/AGENTS.md` hoặc `frontend/AGENTS.md` theo phạm vi. Đối chiếu hướng dẫn với mã thực thi, nơi gọi và test tại cùng commit.
3. Khi dựa vào nguồn ngoài để giải thích quyết định, nêu commit, đường dẫn và hàm đã kiểm tra. Nếu chưa xác minh được, ghi rõ phần còn thiếu. Không suy đoán API, quyền hoặc hành vi từ tên tệp, README hay bảng ánh xạ.
4. Chỉ áp dụng phần cần thiết. Tránh tạo thêm agent, lớp trung gian, dependency hoặc bản sao của logic đã có. Chạy lại ca tái hiện và test hồi quy liên quan theo mục 9. Với thay đổi về quyền, kiểm tra cả trường hợp được phép và bị từ chối.

Khi tham khảo cách tách trách nhiệm trong `backend/AGENTS.md`, giữ route FastAPI trong `src/api/` gọn, kiểm tra đầu vào bằng schema, giao việc điều phối cho `src/workflows/` và dùng lại policy trong `src/guardrails/`. Không tạo thêm thư mục `services/` chỉ để khớp cấu trúc bên ngoài.

### Tra cứu theo nghiệp vụ

Đường dẫn ở cột giữa tính từ `backend/app/` của Bag of Words. Cột cuối chỉ dẫn cách đối chiếu với đặc tả Agentic Data. Kiểm tra mã và test trước khi kết luận một chức năng đã hoàn thành.

| Mã và nghiệp vụ | Mã nguồn Bag of Words | Điểm cần kiểm tra ở Agentic Data |
| --- | --- | --- |
| UC01 · Upload Excel, CSV | `routes/file.py` → `upload_file()`, `services/file_service.py` | Theo luồng từ `src/api/documents.py` đến kiểm định và công bố ở mục 4. |
| UC02 · Đọc và phân tích dữ liệu bằng AI | `ai/tools/implementations/read_file.py`, `ai/tools/implementations/inspect_data.py` | Tham khảo cách chuyển `session_file_id` giữa các tool. Có thể dùng `document_id` và `result_id` để giảm context. Kiểm tra quyền mỗi lần dùng ID. |
| UC03 · Hỏi đáp bằng ngôn ngữ tự nhiên | `ai/context/`, `ai/agent_v2.py` | Đối chiếu ContextHub với ngữ cảnh phiên đã lọc qua Pre-Agent, Planner với vòng lặp ReAct trong `src/workflows/chat.py`. |
| UC04 · Tìm kiếm nguồn dữ liệu | `ai/tools/implementations/search_files.py`, `ai/tools/implementations/list_files.py` | Chỉ liệt kê nguồn đã công bố và metadata được phép xem. Tìm theo kỳ nghiệp vụ ở mục 7. |
| UC05 · Chọn tool | `ai/registry.py`, `ai/tools/schemas/`, `ai/tools/implementations/` | Đối chiếu tên, schema và hàm thực thi trước khi thêm tool. Kiểm tra xem tool hiện có đã đáp ứng yêu cầu chưa. |
| UC06 · Phân tích nhiều bước | `ai/runner/tool_runner.py`, `ai/runner/policies.py` | Tham khảo ToolRunner, RetryPolicy và TimeoutPolicy. Kiểm tra Pre-Tool mỗi lần gọi, lọc kết quả qua Post-Tool trước bước tiếp theo và chống trùng khi retry. |
| UC07 · Tạo biểu đồ | `ai/tools/implementations/create_data.py` | Áp dụng cùng quyền cho dữ liệu vẽ, nhãn và giá trị hiển thị khi rê chuột. |
| UC08 · Xuất Excel, CSV | `routes/step.py` tạo CSV/XLSX và gọi ghi sự kiện `data.exported` | Tạo file mới từ kết quả đã qua kiểm tra ở UC14. |
| UC09 · Đọc tài liệu phi cấu trúc | `ai/tools/implementations/read_file.py` | Với DOCX, kiểm tra quét dữ liệu nhạy cảm trước khi lập chỉ mục và quyền từng đoạn khi truy xuất ở `src/knowledge/`. |
| UC10 · Phân quyền tool | `ai/registry.py` → `ToolRegistry.list_tools()` | Lọc danh mục chưa chứng minh quyền thực thi theo bốn phòng. Thử gọi trực tiếp tool bị cấm và kiểm tra backend từ chối. |
| UC11 · Theo dõi thực thi | `routes/agent_execution.py` → `get_agent_execution_trace()` | Đối chiếu Reporter với tiến trình, trace và audit log. Kiểm tra quyền xem lịch sử và lọc dữ liệu trước khi gửi Langfuse. |
| UC12 · Đánh giá Agent | `ai/tools/implementations/run_eval.py`, `ai/tools/implementations/get_eval_run.py`, `routes/agent_reliability.py` | Tham khảo Judge khi xây dựng bộ đánh giá E01–E90. Theo dõi từng lần chạy, ca kiểm thử, kết quả kỳ vọng và thực tế, chuỗi gọi tool, điểm, độ trễ, chi phí và lý do thất bại. |
| UC13 · Quyền sở hữu file | `services/file_service.py` → `delete_files()` kiểm tra người tạo, quyền quản lý thư mục và file đang dùng cho dashboard trước khi xóa vĩnh viễn | Chỉ người upload được gỡ hoặc khôi phục. Thu hồi truy cập ngay và giữ file trong thùng rác 30 ngày theo mục 8. |
| UC14 · Kiểm tra quyền xuất | `services/step_service.py` → `export_step_authorized()` kiểm tra tổ chức, quyền xem báo cáo và dữ liệu người xem được nhận qua `resolve_step_data()` | Từ chối trước khi tạo file nếu nguồn hoặc cột vượt quyền. Kiểm tra lại quyền và trạng thái nguồn khi tải, kể cả qua link cũ. |

**Ví dụ lần theo lỗi.** Nếu câu hỏi “Nhân viên kho Hà Nội nào tăng ca trên 30 giờ tháng trước?” cho kết quả sai, kiểm tra lần lượt kỳ dữ liệu, nguồn HR01 và HR02, khóa `employee_id`, tổng giờ theo nhân viên rồi điều kiện `> 30`. Nếu chỉ file xuất sai, so sánh kết quả đã lọc với dữ liệu đưa vào bước tạo file ở UC14 và UC08 trước khi sửa prompt.

**Test tham khảo trong Bag of Words.** Đọc `backend/tests/unit/test_read_file_session_files.py` khi mất tham chiếu file, `backend/tests/e2e/test_step_export.py` khi lỗi xuất và `backend/tests/e2e/rbac/test_file_delete_and_generated_files.py` khi lỗi quyền xóa. Viết ca hồi quy theo policy của Agentic Data trong `tests/`.

### Các ràng buộc riêng cần kiểm tra khi áp dụng

Chưa xác minh Bag of Words áp dụng cùng schema theo phòng, quy trình quét PII và duyệt cột, quyền từng cột hay cơ chế thu hồi và khôi phục như Agentic Data.

- **Công bố và duyệt cột** (mục 4). CCCD trong `employee_note` chặn cả file. Nếu chỉ có cột lạ như `uniform_size` và các kiểm tra khác đều đạt, chính người upload phải duyệt từng cột. Quyền đọc của cả bốn phòng chỉ áp dụng cho cột đã duyệt trong lần upload đó.
- **Chỉ số và JOIN** (mục 5). Vận hành có thể nhận chi phí nhân công trên mỗi đơn theo phạm vi được duyệt. Chặn việc suy ra lương cá nhân qua bộ lọc hoặc JOIN, kể cả khi từng nguồn đều được phép đọc.
- **Thu hồi dữ liệu** (mục 8). Khi gỡ nguồn, kiểm tra cả màn hình xem dữ liệu, Agent, RAG, cache, lịch sử kết quả, báo cáo dẫn xuất và link tải cũ.

Dashboard tương tác nâng cao, lập lịch báo cáo, MCP client và mở rộng metadata quan hệ nhiều bảng là hướng tham khảo cho phiên bản sau. JOIN có kiểm soát vẫn thuộc MVP.

### Cây thư mục tham khảo của Bag of Words (rút gọn)

```text
bagofwords/
├── .agents/
├── .claude/
├── .github/
│   ├── actions/
│   └── workflows/
├── audit/
├── backend/
│   ├── alembic/
│   ├── app/
│   │   ├── ai/
│   │   ├── core/
│   │   ├── data_sources/
│   │   ├── ee/
│   │   ├── errors/
│   │   ├── models/
│   │   ├── routes/
│   │   ├── schemas/
│   │   ├── serializers/
│   │   ├── services/
│   │   ├── settings/
│   │   ├── static/
│   │   ├── streaming/
│   │   ├── templates/
│   │   └── utils/
│   ├── demo-datasources/
│   ├── email_sandbox/
│   ├── loadtest/
│   ├── scripts/
│   └── tests/
├── configs/
├── deploy/
│   ├── airgap/
│   └── sandbox/
├── docs/
│   ├── guides/
│   ├── qa/
│   ├── releases/
│   ├── research/
│   └── screenshots/
├── documents/
├── examples/
├── frontend/
│   ├── assets/
│   ├── components/
│   ├── composables/
│   ├── layouts/
│   ├── middleware/
│   ├── pages/
│   ├── plugins/
│   ├── public/
│   ├── server/
│   ├── tests/
│   └── utils/
├── integrations/
│   └── mcp/
├── k8s/
├── lab/
├── locales/
├── media/
├── sbom/
├── scripts/
├── tools/
├── AGENTS.md
├── CHANGELOG.md
├── Dockerfile
├── README.md
├── bow-config.yaml
├── docker-compose.dev.yaml
├── docker-compose.yaml
└── start.sh
```
