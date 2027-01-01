# Hợp đồng gọi tool

- Khi đối soát toàn bộ hóa đơn, `reconcile_payments` nhận `include_totals` mặc định là `false`. Khi bật, kết quả bổ sung số giao dịch duy nhất `transactions`, tổng hóa đơn `invoiced_vnd` và tổng đã trả `paid_vnd` sau khi loại trùng theo nguồn và mã giao dịch.
- Chế độ `completion_rate` của `aggregate_data` trả `series` theo kho tính bằng phần trăm và `counts` theo kho dạng `[số đơn completed, tổng số đơn]`. Biểu đồ giữ cả hai trường. Mẫu số gồm cả đơn chưa hoàn thành trong kỳ.


- `tools/list` trả tên, mô tả và `inputSchema` cho tool được phép thấy. Backend kiểm quyền lại tại `tools/call`.
- `tools/call` nhận tên đã đăng ký và object tham số. Pydantic từ chối field lạ và kiểu sai. Dữ liệu model cung cấp không được dùng làm danh tính hoặc thay đổi policy.
- Lỗi từ chối quyền, tham số sai, thiếu dữ liệu và lỗi MCP có trạng thái riêng. Backend dừng khi quyền bị từ chối. Post-Tool kiểm kết quả và nguồn trước khi dùng hoặc trả về.
- Xuất file và biểu đồ chỉ nhận dữ liệu dẫn xuất đã được kiểm định. Link tải được xác thực lại tại API hiện hành.
