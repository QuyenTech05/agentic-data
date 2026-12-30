# 04 · Hợp đồng dữ liệu và quyền truy cập

[Điểm bắt đầu](../START-HERE.md) · [Ma trận từng trường](contracts/fields.csv) · [Ma trận từng tool](contracts/tools.csv)

Hai CSV là cấu hình đề xuất cho dữ liệu giả lập. Codex có thể đọc trực tiếp hoặc chuyển thành policy định kiểu có kiểm thử. Giữ một nguồn cấu hình duy nhất khi triển khai. Mọi quyền mới phải có ca kiểm thử cho phép và từ chối.

## Đọc ma trận

- Mỗi dòng trong fields.csv ứng với một cột của một loại file. Với DOCX, section và content là trường sau khi parse, không phải tiêu đề bắt buộc của bảng Word.
- READ cho phép đọc trực tiếp trong phạm vi được cấp. DENY chặn cả đọc, lọc, sắp xếp, nhóm và dùng làm khóa JOIN trực tiếp. Không có định nghĩa thì từ chối trừ trường đã duyệt riêng theo file.
- Với bảng đã xuất bản, mặc định đề xuất cho phép xuất trường READ trong kết quả hợp lệ. Quyền tải bản gốc phụ thuộc phòng sở hữu. Không dùng quyền gọi export_data để bỏ qua quyền trường.
- Chỉ tài khoản upload được tự duyệt từng cột mới và chịu trách nhiệm. Ngoại lệ cột mới được duyệt chỉ thêm quyền đọc cho cả bốn phòng trên đúng document_id. Khi chỉ có quyền với cột mới, chỉ hiện cột đó cùng nhãn nguồn tối thiểu, không mở các cột còn lại hoặc tự cấp quyền JOIN.
- ALLOW ở tools.csv chỉ cho phép đề xuất tool. Vẫn phải đánh giá quyền trên dữ liệu, kỳ, hành động, JOIN, nguồn và kết quả. Tool chưa triển khai không được đăng ký.
- Đề xuất kiểu dữ liệu: string bảo toàn số 0 đầu, int là số nguyên, decimal cho giờ, money dùng Decimal, date theo YYYY-MM-DD, month theo YYYY-MM, datetime có múi giờ. Dữ liệu tiền demo dùng VND. Không tổng hợp lẫn tiền tệ.
- Một trường nhạy cảm được phép xuất hiện trong schema đã duyệt không tự cấp quyền xem cho phòng khác. Chỉ trả lỗi có mã và vị trí nếu upload vi phạm.

## Quyết định quyền theo thứ tự

1. Lấy Actor từ phiên đang hiệu lực. Xác nhận hành động được phép theo vai trò hoặc theo quyền sở hữu khi duyệt cột, gỡ và khôi phục.
2. Chỉ tìm nguồn đã công bố còn hiệu lực. Với công cụ chỉ số, backend chọn nguồn riêng theo hợp đồng chỉ số. Không tiết lộ danh sách nguồn cấm.
3. Kiểm tra mọi tham chiếu trường trong kế hoạch trước khi thực thi. Không nhận biểu thức SQL, tên bảng vật lý hay đường dẫn do model tự đưa vào.
4. Áp phép chiếu cột và điều kiện ngay ở repository. Với RAG, lọc quyền trước truy xuất và xác minh từng đoạn trước khi tạo context.
5. Trước khi trả, xác minh schema đầu ra, nguồn, generation và quyền hiện tại. Áp cả cho tổng số dòng, tiêu đề biểu đồ, citation và trang kết quả tiếp theo.
6. Từ chối nếu thiếu policy. Không giản lược âm thầm yêu cầu bị cấm thành một kết quả có vẻ đầy đủ. Có thể gợi ý phương án hợp lệ.

## Khóa nghiệp vụ đề xuất

| Loại | Khóa hoặc phạm vi |
|---|---|
| HR01 / HR02 / HR03 | employee_id theo kỳ / employee_id + work_date + shift_id / employee_id + warehouse_id + payroll_month |
| AC01 / AC02 / AC03 / AC04 | invoice_id / payment_source + transaction_id / expense_id / invoice_id theo kỳ |
| FI01 / FI02 / FI03 | department_id + period / warehouse_id + period / reporting_period |
| OP01 / OP02 / OP03 | order_id / warehouse_id + sku + snapshot_time / employee_id + work_date + shift_id |
| HR04 / FI04 / OP04 | document_id + vị trí đoạn, kèm kỳ hoặc thời gian hiệu lực |

Trong dữ liệu mẫu, một nhân viên chỉ có một kho trong một ca. Nếu phát hiện khác giả định, báo xung đột, không tự chọn kho. Dùng kho của sự kiện khi tính lịch sử.

Áp dụng [quy tắc chặn công bố trùng](03-PIPELINE.md) trước khi khai thác. Nếu hai báo cáo khác hash có số liệu xung đột, dừng tính và xử lý theo E10. Với giao dịch trùng khóa nhưng khác số tiền, báo `conflict` theo E06.

## JOIN và chỉ số

| Trường hợp | Quy tắc thực thi |
|---|---|
| Tăng ca HR01 + HR02 | HR và OPERATIONS. Lọc theo work_date, warehouse_id của HR02. Cộng theo employee_id trước khi lọc tổng giờ. Ghép đúng một hồ sơ cùng kỳ, không nhân dòng |
| Đối soát AC01 + AC02 | ACCOUNTING. Loại trùng giao dịch, cộng theo invoice_id và currency, rồi so với amount. Hiện thiếu, khớp, thừa hoặc xung đột |
| Chi phí/đơn HR03 + OP01 | Tool cố định. Tổng total_labor_cost theo kho và tháng chia số order_id riêng biệt đã hoàn thành cùng kho và tháng. Chỉ trả kỳ, kho, chỉ số và đơn vị |
| Năng suất HR02 + OP03 | Tổng completed_units chia tổng hours có cùng nhân viên, kho, ngày, ca. hours đã bao gồm tăng ca. Kiểm tra đủ hai phía trước khi tính |
| Lệch ngân sách AC03 + FI02 | Tổng chi phí vận hành thực tế trừ ngân sách kho cùng kỳ, cùng tiền tệ và phạm vi hạch toán. Số dương là vượt |
| Tổng hợp lương HR03 | Tổng net_salary theo kỳ ở cấp phòng được phép hoặc toàn công ty. Chỉ nhóm theo trường có sẵn và đã duyệt |
| Lợi nhuận khách hàng | Chưa có quy tắc phân bổ chi phí tới customer_id. Giữ tool tắt cho tới khi có quy tắc và dữ liệu đối chứng |

Các mô tả KPI là đề xuất cho demo. Không cho JOIN tự do. Chỉ mở từng loại JOIN sau khi có kiểm thử số dòng, quyền và tính đúng. Không JOIN trực tiếp từng dòng lương với từng đơn hàng.

**Bảo vệ tổng hợp.** Quyền chỉ số không cấp READ cho nguồn. Giới hạn tham số theo kho và tháng cố định. Cấm trừ một cá nhân hoặc ghép nhóm chồng lấn để suy luận. Nếu chưa cấu hình ngưỡng hoặc chưa chứng minh tổ hợp an toàn, chặn KPI nhạy cảm. Ngưỡng mẫu chỉ dùng trong test, không coi một ngưỡng duy nhất là đủ để chống suy luận.

**Còn mở.** Cần xác nhận ngưỡng và nhóm được phát hành, định nghĩa chi phí khách hàng, phạm vi nội dung từng DOCX và quyền chi tiết trước sử dụng thật. Trong demo chỉ chia sẻ chéo các DOCX mẫu đã được thiết kế cho cùng một phạm vi độc giả trên toàn văn bản.
