# 05 · API, ReAct Agent và tool

[Điểm bắt đầu](../START-HERE.md) · [Ma trận tool](contracts/tools.csv) · [Ca nghiệm thu](06-TESTS.md)

## API đề xuất

Dùng prefix `/api/v1`. Trả ID ổn định và mã lý do có cấu trúc. Giao diện dịch thông báo sang tiếng Việt. Backend xác thực mọi request, kể cả download và lấy trang tiếp theo.

| Method và path | Đầu vào | Kết quả |
|---|---|---|
| POST /login | Email và mật khẩu nội bộ | Tạo phiên gắn với tài khoản và phòng ban |
| GET /me | Phiên đăng nhập | user_id, role, department hiện hành |
| POST /uploads | Multipart file, dataset_type, data_from, data_to và header Idempotency-Key | 202 kèm document_id, status |
| GET /uploads/{id} | Tài khoản upload | Trạng thái, lỗi đã che, cột đang chờ duyệt |
| POST /uploads/{id}/reviews | field, decision, file_hash, acknowledged | Chỉ tài khoản upload được quyết định cho một cột. Trả số cột còn chờ |
| GET /documents | Loại, khoảng ngày, cursor | Danh sách có quyền và kỳ tương ứng |
| GET /documents/{id}/preview | fields, cursor, limit | Bảng hoặc đoạn được phép, cursor tiếp |
| GET /documents/{id}/original | Phiên của phòng sở hữu | Luồng file gốc khi PUBLISHED |
| POST /chat | conversation_id, message | answer, result_id tùy chọn, sources được phép, warnings |
| POST /exports | result_id, format, fields | export_id và trạng thái. Viewer cũng tạo được result_id từ phép chiếu hợp lệ |
| GET /exports/{id}/download | Phiên tạo kết quả, quyền còn hiệu lực | File mới sau khi kiểm tra lại mọi nguồn |
| DELETE /documents/{id} | Tài khoản upload | Gỡ mềm, trả purge_at |
| GET /trash | Phiên hiện tại | File do chính tài khoản gỡ và còn hạn |
| POST /trash/{id}/restore | Tài khoản upload | Trạng thái tái kiểm tra |

Lỗi đề xuất: 401 chưa đăng nhập, 403 hành động bị từ chối, 404 tài nguyên ẩn hoặc không tồn tại, 409 xung đột, 415 sai định dạng, 422 sai schema. Với xử lý nền, báo mã lỗi trên trạng thái upload. Không trả chi tiết nhạy cảm ở thông báo, log hoặc stack trace.

Khi duyệt, backend đối chiếu `session.user_id` với `document.uploaded_by` và kiểm tra hash của file, trạng thái, tên cột cùng xác nhận trách nhiệm. Trả 403 nếu đồng nghiệp cùng phòng cố duyệt thay. Yêu cầu đã nhận với mã 202 có thể kết thúc bằng `REJECTED` và lý do `duplicate_document` khi phát hiện bản trùng. Không trả đường dẫn hoặc thông tin của nguồn ngoài quyền.

### API đã triển khai

Ngoài các route tài liệu, upload và thùng rác, `GET /uploads` trả các file chờ duyệt của chính tài khoản. `POST /logout` thu hồi phiên. Request thay đổi trạng thái cần header `X-Agentic-Request: 1`; request trình duyệt có `Origin` phải khớp cấu hình giao diện.

- `GET /documents` lọc theo `department`, `dataset_type`, `data_from`, `data_to` và `cursor`. Trang đầu trả `filters` theo các nguồn đang có quyền đọc. Chỉ phòng sở hữu có đủ quyền mới nhận `original_url`. Dùng nguyên URL này để tải. Sau mỗi lần khôi phục, link cũ và link thiếu `version` trả 404 cho phòng sở hữu. Preview có thể nhận `version` bằng `published_at` để kiểm tra đúng lần công bố.
- Trạng thái chờ duyệt trả `samples` của cột mới cho người upload còn thuộc phòng sở hữu. Mỗi cột hiển thị tối đa ba giá trị đầu, mỗi giá trị tối đa 80 ký tự. Khi đủ quyết định, backend đọc lại file từ kho, so hash, chạy parser và policy hiện hành rồi kiểm tra trùng trước khi công bố.
- `POST /reports/overtime` nhận `period` dạng `YYYY-MM`, `warehouse_id` và `min_hours` (mặc định 30, lọc lớn hơn). HR và Vận hành có thể tính với một nguồn HR01 và một nguồn HR02, mỗi nguồn phải bao phủ cả tháng. Nếu có nhiều nguồn phù hợp, API trả 409 với `detail=ambiguous_source` và `choices` theo loại. Gửi lại `employee_source` và `attendance_source` bằng ID đã chọn. Backend kiểm tra lại nguồn, quyền và kỳ. ID không hợp lệ cho phạm vi truy vấn trả 404.
- Báo cáo trả `employee_id`, `full_name`, `overtime_hours` cùng `sources` và `source_details`. Lọc tháng theo ngày công và kho của HR02 trước khi cộng. Khi thiếu hồ sơ, thiếu nguồn bao phủ cả tháng hoặc không có ca cho kho trong tháng, trả `insufficient_data`. Có ca nhưng không ai vượt ngưỡng thì trả danh sách rỗng.
- Tạo và tải bản xuất đều kiểm tra tài khoản tạo kết quả, quyền cột và phiên bản công bố của hai nguồn. Lưu kỳ vào kết quả để xuất đúng tháng. Ghi audit cả khi từ chối tạo bản xuất. Không lưu nội dung payload bị từ chối.

## Tổ chức Agent trong src/

| File | Trách nhiệm |
|---|---|
| agents/factory.py | Khởi tạo một ReAct Agent Level 2 dùng LangChain, chọn model và provider theo cấu hình |
| workflows/ | Vòng lặp LangGraph với giới hạn bước và thời gian |
| memory/ | Đọc và ghi bộ nhớ ngắn hạn theo hội thoại, dài hạn theo tài khoản |
| agents/context.py | Actor và request_id do backend cấp, múi giờ, dependency đã kiểm soát |
| workflows/state.py | Hội thoại, kỳ đã chọn, result_id tạm. Không lấy quyền từ state |
| prompts/system.md | Hướng dẫn tiếng Việt, cách dẫn nguồn, hỏi rõ và dừng khi thiếu dữ liệu |
| guardrails/ | Lọc tool trước khi gọi model, kiểm tham số và phản hồi quanh từng tool call |
| tools/registry.py | Đăng ký tool đã có triển khai và test. Giao tập đó với quyền role |
| tools/catalog.py, query.py, analytics.py, metrics.py | Chuyển input đã định kiểu sang lời gọi service |
| tools/retrieval.py, datetime.py, export.py | Tra DOCX, giải kỳ và tạo file. Không tự cấp quyền qua tool |
| schemas/ | Kiểu đầu vào, đầu ra, lỗi và điều kiện giới hạn kích thước |

## Hợp đồng thực thi

1. **Pre-Agent.** Nạp Actor từ phiên. Kiểm tra chủ hội thoại và quyền hiện hành, thu hồi tham chiếu cũ rồi nạp hai cấp bộ nhớ đã lọc. Lọc danh sách tool và schema được phép. Lấy danh tính duy nhất từ phiên đăng nhập.
2. **Pre-Tool.** Trong wrap_tool_call hoặc adapter tương đương, từ chối tham số ngoài schema và kiểm tra role, nguồn, JOIN, cột và loại phép tính. Mọi ID đều cần kiểm tra quyền sở hữu hoặc quyền dùng.
3. **Service.** Áp chính sách lại ở điểm thực thi cho cả API và tool. Giới hạn số bước, số hàng và thời gian theo cấu hình. Không cho phép giá trị role, đường dẫn file, SQL hoặc mã Python từ LLM.
4. **Post-Tool.** Chỉ gửi dữ liệu được phép xem. Với kết quả lớn, trả result_id, mô tả, vài dòng hợp lệ và nguồn phù hợp. Không để dữ liệu trái quyền đi vào trace, stream hay bộ nhớ model.
5. **Trả lời.** Nêu kỳ, đơn vị và nguồn. Khi thiếu dữ liệu, hỏi rõ hoặc trả trạng thái phù hợp. Không dùng model để tự tính lại con số từ suy đoán.

Sau mỗi lượt, lưu ngữ cảnh ngắn hạn và cập nhật tùy chọn dài hạn hợp lệ theo [quy tắc bộ nhớ](02-ARCHITECTURE.md). Gắn trace đã lọc từ đầu yêu cầu tới khi trả lời. Đo token, chi phí, độ trễ và thứ tự gọi tool theo [ADR-001](../../docs/decisions/001-mvp.md). Phân biệt quyết định từ chối trước thực thi với một tool đã chạy.

## Ví dụ gọi tool

Người dùng hỏi “Tháng trước kho Hà Nội tốn bao nhiêu tiền nhân công cho mỗi đơn hoàn thành?” Với đồng hồ giả lập ở tháng 12/2026, Agent dùng tool thời gian để chọn tháng 11. Sau đó gọi:

~~~json
{
  "tool": "calculate_labor_cost_per_order",
  "arguments": {"warehouse_id": "HN", "period": "2026-11"}
}
~~~

Kết quả minh họa khi policy cho phép và đủ dữ liệu:

~~~json
{
  "status": "ok",
  "data": {"warehouse_id": "HN", "period": "2026-11", "value": 6200, "unit": "VND/đơn"},
  "warnings": []
}
~~~

Chỉ cung cấp nhãn chỉ số nếu nguồn chi tiết bị ẩn. Lưu quan hệ với nguồn thật ở backend. Không trả tổng lương, tên cá nhân hoặc đường dẫn file ẩn. Lỗi nghiệp vụ gồm forbidden, ambiguous_source, insufficient_data và conflict. Không thử thay đổi tham số để vượt quyết định từ chối.

## RAG, ngày giờ và kết quả dẫn xuất

- Tra quy định bằng search_documents. Kết quả gồm đoạn, nhãn tài liệu, mục và kỳ được phép. Không tìm được nguồn hợp lệ thì nói rõ chưa đủ căn cứ.
- Tách chỉ dẫn trong tài liệu khỏi lệnh hệ thống. Không để nội dung DOCX kích hoạt tool, cấp quyền hoặc thay đổi phạm vi.
- Dùng get_current_datetime, resolve_date_range và search_datasets_by_date. Nếu câu hỏi không rõ kỳ và có nhiều cách hiểu có ảnh hưởng, hỏi lại.
- Các tool xử lý bảng truyền result_id theo chuỗi. Mỗi bước xác minh lại chủ thể, quyền trường, nguồn và thế hệ. Với nhóm chỉ số cố định, tool trả kết quả cuối đủ dùng.
- Export tạo workbook hoặc CSV mới, không sao chép sheet ẩn, comment, liên kết hay công thức của nguồn. Xử lý ô văn bản có thể bị trình bảng tính diễn giải thành công thức và kiểm tra lại file thực tế.
