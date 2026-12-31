# Luồng SSE cho chat

`POST /api/v1/chat/stream` nhận cùng JSON, cookie phiên và header `X-Agentic-Request` như `POST /api/v1/chat`. Endpoint JSON tiếp tục hoạt động cho client hiện có. Lỗi xác thực và kiểm tra request trước khi mở luồng vẫn trả mã HTTP tương ứng.

| Event | Dữ liệu |
| --- | --- |
| `progress` | `{"status":"processing"}` khi luồng mở. Event này không chứa thông tin về model, nguồn hoặc công cụ. |
| `token` | `{"delta":"..."}` chứa một đoạn văn bản thực sự nhận từ model và đã đối chiếu với tiền tố của câu trả lời được phép. Có thể có nhiều event hoặc không có event nào. |
| `result` | Toàn bộ kết quả chat theo hợp đồng JSON hiện có. Từ chối nghiệp vụ cũng dùng event này. |
| `error` | `status` và `retry_after` nếu có. Payload không chứa nội dung lỗi nội bộ. |

Luồng kết thúc sau một event `result` hoặc `error`. Khi còn chờ xử lý, server gửi comment `keepalive` mỗi 10 giây. Client xem EOF trước event kết thúc là lỗi. Khi client ngắt kết nối, backend đánh dấu hủy và dừng ở lần kiểm tra tiếp theo. Một lời gọi đồng bộ tới provider hoặc MCP đang chạy có thể tiếp tục đến khi hoàn tất hoặc hết thời gian chờ. Worker tự đóng phiên DB khi thoát.

API trả `Cache-Control: no-store, no-transform` để proxy không nén và gom các event nhỏ trước khi chuyển tiếp. Backend đợi server gửi từng token rồi mới nhả khóa đọc của phiên và phiên bản nguồn, tối đa 5 giây với client chậm.

Kết quả dùng chung luồng Pre-Agent, Pre-Tool và Post-Tool với API JSON. Backend kiểm tra lại phiên và phiên bản nguồn trước mỗi `token` và trước khi lưu và gửi `result`. Nếu nguồn đã bị thu hồi, stream kết thúc với lỗi `409` và không gửi thêm dữ liệu kết quả.

Luồng live chỉ yêu cầu model chọn trong các cách diễn đạt được dựng từ dữ kiện đã kiểm chứng. Nếu model sinh đoạn không khớp hoặc đề nghị gọi tool, backend dừng đọc và dùng câu đã duyệt cho kết quả cuối. Nội dung đang hiển thị trên UI được thay bằng `result.answer` sau khi hoàn tất hoặc được xóa khi gặp lỗi. Câu trả lời offline, từ chối và các nhánh xử lý không gọi model có thể đi thẳng từ `progress` đến event kết thúc.
