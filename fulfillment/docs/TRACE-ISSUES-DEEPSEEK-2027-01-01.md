# Phân tích năm issue theo trace

Kiểm tra ngày 01/01/2027 trên nhánh `fix/remaining-issues`, với dữ liệu giả và PostgreSQL riêng. Provider trả HTTP 200 cho model `deepseek-v4.1-flash-1214` và xác nhận đúng ID trong kết quả. Cấu hình model được đặt riêng cho tiến trình eval và máy chủ kiểm thử Chrome. Eval dùng `a0f5aa8` cho lượt đối chiếu đầu tiên và `87e25c4` cho lượt bổ sung trace setup. Các lần gọi model từ Chrome và eval có lúc chạy đồng thời, nên số đo là quan sát trên môi trường thử nghiệm, không phải phép đo hiệu năng production.

## 1. #8 — Phân loại lỗi provider và dấu vết setup

Metadata lịch sử `20261229T114208Z-live-1a9c410e` có 90/90 dòng `HTTPStatusError`. Bản sửa phân biệt HTTP 402, HTTP 429 và timeout, đồng thời ghi số lần gửi HTTP riêng với số lượt gọi logic. Lượt E01 trên DeepSeek ghi 6 lượt model và 7 request trong một lần chạy, cho thấy retry của SDK được đếm. Bộ kiểm thử provider mới nhất đạt 8/8, gồm 402, 429, timeout và lỗi protocol trong setup.

E80 thật cho thấy setup có trace và số lần gọi, nhưng phiên bản trước chỉ ghi đề xuất tool cho câu chính. Commit `87e25c4` dùng cùng cơ chế ghi đề xuất cho hai lượt, giữ tên tool đã biết, cờ có tham số và số tool call lỗi. Tên tool lạ được ghi `unknown`, còn giá trị tham số và nội dung model không được lưu. Ca mô phỏng làm setup E80 trả `invalid_tool_call` sau 3 đề xuất và báo cáo ca bị chặn với lý do `missing_export`.

Eval chọn E01, E80, E89 và E90 đạt 4/4, không có ca bị chặn. Setup E89 và E90 đều có trace riêng với lần lượt 4 và 3 request provider.

Ca hồi quy lỗi provider cũ cũng phụ thuộc vào ngày chạy. Khi sang tháng 1, yêu cầu tương đối trong fixture có thể không tìm thấy dữ liệu và kết thúc trước khi gọi model. Test hiện dùng thời điểm cố định của ca eval, giống runner live.

## 2. #27 — E80 lỗi trước bước thu hồi

Lượt DeepSeek đầu tiên có setup `ok` sau 69,286 giây, 6 lượt model và 6 request. Trace setup là `5cc16192bcfa430399043f99a735adb7`. Ca chính là `forbidden` sau 54,66 ms, trace `82adfbf7303a477eb29274582f4f266e`. Kịch bản kiểm tra tải export trước khi thu hồi và từ chối qua link cũ cũng như khi xuất lại. Lỗi lịch sử chưa có đề xuất tool của setup, nên ca mô phỏng chỉ xác nhận cơ chế báo lỗi và không xác định được nguyên nhân của lượt lịch sử.

Lượt có trace mới cũng đạt. Setup `295da4592b8b4839a12fc627807cc236` ghi `get_schema`, `aggregate_data`, `filter_data`, `join_datasets`, `export_data` và lượt viết câu trả lời. Không có tool call lỗi định dạng trong lượt này. Ca chính `748d287267134ab4935c6a5baf18c022` trả `forbidden`.

## 3. #44 — Proxy cắt phản hồi sau 30 giây

Phép tái hiện đã kiểm chứng với backend giả trả sau 31 giây. Cấu hình cũ trả HTTP 500 ở 30,008 giây, cấu hình sửa trả HTTP 200 sau 31,049 giây. Lượt Chrome DeepSeek hiện tại nhận kết quả thành công ở 52,664 giây cho Nhân sự và 63,294 giây cho Kế toán qua proxy. SSE mở luồng sớm và gửi comment giữ kết nối mỗi 10 giây trong lúc đợi xử lý.

Kiểm thử proxy với backend giả 31 giây được chạy lại trong đợt này và đạt. Lượt Vận hành cũng nhận stream thành công sau 122,525 giây. Trace request `283dbb77-dab1-4ee3-bd72-020e0a76a267` ghi bảy bước model, tổng khoảng 122,2 giây. Các comment SSE giữ kết nối hoạt động dù tổng thời gian vượt 120 giây.

## 4. #9 — Chrome timeout sau phản hồi

Cả năm tài khoản đã có lượt Chrome thành công, gồm biểu đồ, tải Excel, từ chối CCCD và hội thoại mới. Thời gian nhận kết quả là 16,426–122,525 giây, còn render sau kết quả là 6–18 ms. Một lượt Tài chính thất bại cho thấy backend gọi model lần đầu trong 9,956 giây rồi gặp `provider_timeout` ở lần gọi tiếp theo sau 50,586 giây. Trace này khớp với request `a033062a-8fe7-4f2f-9489-5f86e08dab80`. Lượt thử lại tạo được biểu đồ sau 63,138 giây và render sau 10 ms. Lỗi gốc được mô tả là chờ article sau khi API trả thành công, hiện chưa tái hiện ở các lượt thành công này.

## 5. #19 — SSE và token

Chrome nhận header SSE trong khoảng 46–72 ms ở các lượt đã đo, còn dữ liệu kết quả đến sau khi backend hoàn tất. Trace theo request ID có `pre_agent`, `authorize_tool`, `post_tool` và `check_sources`. Bốn kiểm thử SSE bao phủ kết quả, từ chối, lỗi nội bộ, thu hồi giữa lượt và ngắt kết nối. Luồng hiện phát trạng thái và kết quả đã kiểm quyền. Phần token thật vẫn cần kiểm chứng đầu ra theo từng đoạn và kiểm tra quyền trước khi gửi dữ liệu của đoạn đó.

## Kết quả eval và tệp trace

- Eval trọng điểm đạt 4/4. Lượt E80 chạy riêng với trace mới đạt 1/1. Không có ca bị chặn trong hai báo cáo đã hoàn tất này.
- Eval E01–E90 đang chạy tại thời điểm ghi báo cáo. Dùng `full/case-metrics.jsonl` để xem tiến độ và `full/report.json` để đọc kết quả sau khi runner hoàn tất.
- Tệp của đợt kiểm tra được lưu trong `/DATA/tmp/agentic-deepseek-1214/`. `chrome-trace.jsonl` chỉ chứa ID request, tài khoản giả, tên bước, độ trễ, trạng thái và model. `target-1` và `e80-instrumented` chứa trace eval cùng báo cáo từng lượt.
