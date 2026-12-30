# MCP cho tool của AI Agent

Toàn bộ tool AI Agent đang bật phải thực thi qua MCP trong cả chế độ live và offline. Bao gồm tra cứu nguồn và schema, ngày giờ, truy vấn, lọc, JOIN, tổng hợp, tìm tài liệu, KPI, đối soát, biểu đồ và xuất file. Tool tính lợi nhuận khách hàng giữ trạng thái chưa khả dụng cho tới khi có chính sách nghiệp vụ.

Giữ một Agent và hợp đồng chat hiện có. Backend áp dụng chính sách trên danh tính phiên tại Pre-Agent, kiểm quyền và tham số tại Pre-Tool, rồi lọc kết quả tại Post-Tool. MCP server kiểm lại trước khi chạy. Dữ liệu nhạy cảm bị loại khỏi nội dung gửi LLM. Hai lượt liên tiếp chỉ trao đổi các trường được phép, mã tham chiếu đã kiểm quyền hoặc thống kê cần thiết.

Một ca đạt khi trace xác nhận tool thực thi qua MCP, dữ liệu cuối đúng như trước và các ca bị từ chối dừng ở middleware tương ứng. MCP ngừng hoạt động phải báo lỗi có thể theo dõi và giữ nguyên quyền.
