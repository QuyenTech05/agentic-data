# Kế hoạch bọc tool AI Agent bằng MCP

**Nhánh làm việc** `master`
**Đặc tả** [MCP cho tool của AI Agent](spec.md)

## Quyết định đã xác nhận

Chạy **MCP server nội bộ qua stdio**. Backend là MCP client duy nhất và quản lý tiến trình MCP theo vòng đời ứng dụng. Các đề xuất tham số từ model đi qua schema và policy trước khi gọi server.

## Kỹ thuật và kiểm tra theo AGENTS.md

- Giữ FastAPI, PostgreSQL, MinIO, LangGraph và Next.js. Dùng MCP Python SDK để thực thi giao thức và Pydantic để tạo schema tham số.
- Khai báo và thực thi quyền theo bốn role. Giữ giới hạn kỳ, cột, JOIN, tổng hợp và xuất theo policy hiện có. Thu hồi nguồn tiếp tục làm mất hiệu lực các kết quả phụ thuộc.
- Giữ tích hợp MCP trong `src/tools/`, điều phối trong `src/workflows/`, kiểm quyền và lọc trong `src/guardrails/`. Giữ nguyên các API quản lý nguồn.
- Đo độ trễ và số lần kết nối PostgreSQL đang được giữ trước và sau khi bọc MCP. So sánh cả luồng chat nhiều bước và nhiều yêu cầu đồng thời.

## Các bước

1. Đối chiếu 17 tool đang bật với hàm thực thi. Tách những điểm hiện chỉ ghi trace trong `analyze()` thành lời gọi thực thi thực sự. Giữ cố định công thức, nguồn có thể dùng và kết quả hiện tại.
2. Dùng schema Pydantic ở client và tại MCP server. Truyền danh tính từ ngữ cảnh backend đã xác thực qua kênh nội bộ. Server đối chiếu role và quyền với nguồn, trường và hành động rồi mới gọi hàm thực thi.
3. Chuyển kết quả đã kiểm tra qua Post-Tool. Giữ giá trị chi tiết và file ngoài context LLM khi model chỉ cần số dòng, số nhóm hoặc mã kết quả. Trace lưu tên tool, trạng thái, thời gian và ID đối chiếu.
4. Chuyển dần từ nhóm ngày giờ và catalog sang truy vấn, JOIN, KPI, DOCX, biểu đồ và xuất. Chạy lại cùng bộ test ở mỗi nhóm. Chỉ công nhận một tool đã chuyển khi đường chạy thật đi qua `tools/call`.

Tài liệu kèm theo gồm [nghiên cứu](research.md), [mô hình dữ liệu](data-model.md), [hợp đồng](contracts/tools.md) và [cách xác minh](quickstart.md).
