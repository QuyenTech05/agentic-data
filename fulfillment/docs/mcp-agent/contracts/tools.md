# Hợp đồng gọi tool

- `tools/list` trả tên, mô tả và `inputSchema` cho tool được phép thấy. Backend kiểm quyền lại tại `tools/call`.
- `tools/call` nhận tên đã đăng ký và object tham số. Pydantic từ chối field lạ và kiểu sai. Dữ liệu model cung cấp không được dùng làm danh tính hoặc thay đổi policy.
- Lỗi từ chối quyền, tham số sai, thiếu dữ liệu và lỗi MCP có trạng thái riêng. Backend dừng khi quyền bị từ chối. Post-Tool kiểm kết quả và nguồn trước khi dùng hoặc trả về.
- Xuất file và biểu đồ chỉ nhận dữ liệu dẫn xuất đã được kiểm định. Link tải được xác thực lại tại API hiện hành.
