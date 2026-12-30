# Dữ liệu đi qua MCP

| Thành phần | Nguồn và phạm vi |
| --- | --- |
| Tên tool | Danh sách đăng ký và ma trận role hiện có |
| Tham số nghiệp vụ | Pydantic theo từng tool. Giới hạn kiểu, field, kỳ, khóa JOIN và số lượng theo policy |
| Danh tính | FastAPI xác thực phiên trước. Backend cấp ngữ cảnh cho MCP server qua kênh nội bộ |
| Nguồn | `document_id` và phiên bản công bố của nguồn còn quyền |
| Kết quả | Dữ liệu đã kiểm tra và tham chiếu nguồn cần cho việc thu hồi |
| Trace | Tên tool, mã yêu cầu, trạng thái, thời gian và số lần gọi |
