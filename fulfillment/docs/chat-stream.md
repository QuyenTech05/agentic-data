# Luồng SSE cho chat

`POST /api/v1/chat/stream` nhận cùng JSON, cookie phiên và header `X-Agentic-Request` như `POST /api/v1/chat`. Endpoint JSON tiếp tục hoạt động cho client hiện có. Lỗi xác thực và kiểm tra request trước khi mở luồng vẫn trả mã HTTP tương ứng.

| Event | Dữ liệu |
| --- | --- |
| `progress` | `{"status":"processing"}` khi luồng mở. Event này không chứa thông tin về model, nguồn hoặc công cụ. |
| `result` | Toàn bộ kết quả chat theo hợp đồng JSON hiện có. Từ chối nghiệp vụ cũng dùng event này. |
| `error` | `status` và `retry_after` nếu có. Payload không chứa nội dung lỗi nội bộ. |

Luồng kết thúc sau một event `result` hoặc `error`. Khi còn chờ xử lý, server gửi comment `keepalive` mỗi 10 giây. Client xem EOF trước event kết thúc là lỗi. Khi client ngắt kết nối, backend đánh dấu hủy và dừng ở lần kiểm tra tiếp theo. Một lời gọi đồng bộ tới provider hoặc MCP đang chạy có thể tiếp tục đến khi hoàn tất hoặc hết thời gian chờ. Worker tự đóng phiên DB khi thoát.

Kết quả dùng chung luồng Pre-Agent, Pre-Tool và Post-Tool với API JSON. Backend kiểm tra lại phiên và phiên bản nguồn trước khi lưu và gửi `result`. Nếu nguồn đã bị thu hồi, stream kết thúc với lỗi `409` và không gửi dữ liệu kết quả.

Issue #19 còn phần phát token từ model. Hai dạng câu trả lời hiện dùng kiểm tra toàn văn hoặc đối chiếu với danh sách câu hợp lệ. Để phát từng phần, hướng có thể kiểm thử là giới hạn lượt tạo câu trả lời vào một tập câu đã duyệt rồi kiểm tra mỗi đoạn nhận từ model vẫn là tiền tố hợp lệ. Bất kỳ phần dữ liệu nào phát ra cũng cần kiểm tra phiên và quyền trên nguồn của phần đó. Thiết kế này còn cần quyết định hành vi khi model sinh tiền tố sai sau khi client đã thấy văn bản, cũng như cách xử lý ngắt kết nối hoặc thay đổi quyền giữa hai event.
