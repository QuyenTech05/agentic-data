# Hợp đồng dữ liệu

CSV UTF-8 (có thể BOM) hoặc XLSX: hàng đầu có các cột `ticker,period,scope,metric,value,unit`. Mỗi hàng là một con số. `ticker` gồm chữ/số, `period` là năm 1900–2100, `scope` là `consolidated` hoặc `separate`, `metric` là mã được liệt kê trong `app/metrics.py`, `value` là số thập phân theo định dạng máy (dấu chấm thập phân), `unit` là `VND`, `thousand_VND`, hoặc `million_VND`. Không đoán dấu phân cách hoặc đơn vị. XLSX phải có đúng một sheet dữ liệu; dùng giá trị ô đã lưu, không tính công thức.

Giá trị lưu NUMERIC quy đổi về đồng; nguồn gồm tên file, SHA-256, sheet và số hàng. Mọi fact mới có trạng thái pending; người duyệt phải đối chiếu nguồn trước khi approve. Lịch sử duyệt lưu người và thời điểm. Hệ thống không xác minh cân đối kế toán, không tự phê duyệt, và không lưu file nguồn; người vận hành phải giữ file gốc.

Dữ liệu synthetic không đại diện báo cáo thật. Hợp đồng cố ý hẹp để tránh đoán cấu trúc BCTC và nhầm kỳ, đơn vị hay hợp nhất/riêng lẻ.

Duyệt có thể sửa giá trị VND bằng `approve ID --reviewer TEN --value SO`. Trong một transaction, hệ thống khóa fact pending, cập nhật giá trị và ghi `reviews.old_value_vnd`, `reviews.new_value_vnd`, người duyệt và thời điểm. Các lượt duyệt cũ trước khi có hai cột này có giá trị lịch sử NULL; không suy đoán giá trị đã mất.
