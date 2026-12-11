# Hợp đồng dữ liệu

CSV UTF-8 (có thể BOM) hoặc XLSX: hàng đầu có các cột `ticker,period,scope,metric,value,unit`. Mỗi hàng là một con số. `ticker` gồm chữ/số, `period` là năm 1900–2100, `scope` là `consolidated` hoặc `separate`, `metric` là mã được liệt kê trong `app/metrics.py`, `value` là số thập phân theo định dạng máy (dấu chấm thập phân), `unit` là `VND`, `thousand_VND`, hoặc `million_VND`. Không đoán dấu phân cách hoặc đơn vị. XLSX phải có đúng một sheet dữ liệu; dùng giá trị ô đã lưu, không tính công thức.

Giá trị lưu NUMERIC quy đổi về đồng; nguồn gồm tên file, SHA-256, sheet và số hàng. Mọi fact mới có trạng thái pending; người duyệt phải đối chiếu nguồn trước khi approve. Lịch sử duyệt lưu người và thời điểm. Hệ thống không xác minh cân đối kế toán, không tự phê duyệt, và không lưu file nguồn; người vận hành phải giữ file gốc.

Dữ liệu synthetic không đại diện báo cáo thật. Hợp đồng cố ý hẹp để tránh đoán cấu trúc BCTC và nhầm kỳ, đơn vị hay hợp nhất/riêng lẻ.

Duyệt có thể sửa giá trị VND bằng `approve ID --reviewer TEN --value SO`. Trong một transaction, hệ thống khóa fact pending, cập nhật giá trị và ghi `reviews.old_value_vnd`, `reviews.new_value_vnd`, người duyệt và thời điểm. Các lượt duyệt cũ trước khi có hai cột này có giá trị lịch sử NULL; không suy đoán giá trị đã mất.

## PDF FPT 2024

Chỉ chấp nhận đúng file `FPT-2024-annual.pdf` có SHA-256 `fc9f2c52317e6690ac723266d7d892328cf2c362b3f23e7f88c4fca403c94b52`; tên file không quyết định định dạng. Parser lấy hai cột 2024 và 2023 ở năm dòng VAS trên trang PDF 150–154: tổng tài sản (270), nợ phải trả (300), vốn chủ sở hữu (410), doanh thu thuần (10), lợi nhuận sau thuế tổng (60). Số đọc trực tiếp từ lớp chữ, đơn vị VND, phạm vi hợp nhất; không dùng LLM chép số. `source_sheet=PDF`, `source_row` là số trang PDF vật lý tính từ 1. File, bố cục, cột năm, đơn vị hoặc mã dòng không khớp đều bị từ chối; PDF khác chưa hỗ trợ. Mọi số vẫn pending cho đến khi reviewer đối chiếu và duyệt.

Chú ý dòng vốn chủ sở hữu (410) không bao gồm nguồn kinh phí/quỹ khác (430), nên không mặc định `assets = liabilities + equity` khi thiếu dòng này. Mã revenue nghĩa là doanh thu thuần, không phải doanh thu bán hàng trước giảm trừ.

## PDF Hòa Phát 2024

Hỗ trợ file `HPG-2024-annual.pdf` có SHA-256 `4f203765a2c39a14aa8c78838d3b21db5b03f663b2c4490b801d17427830446d`. Parser xác định mã dòng và cột số theo tọa độ trang PDF 101–103, với cùng năm metric như FPT. Đơn vị VND, phạm vi hợp nhất. Năm so sánh trên bảng cân đối là số tại 1/1/2024 và được lưu kỳ 2023; cần đối chiếu trình bày lại với báo cáo gốc khi so sánh. Vị trí nguồn dùng `source_sheet=PDF` và `source_row` là trang PDF vật lý. File khác hoặc thiếu cột bị từ chối; tất cả fact chờ duyệt.
