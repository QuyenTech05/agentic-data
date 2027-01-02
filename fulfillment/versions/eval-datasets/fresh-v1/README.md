# Bộ kiểm thử độc lập N001–N200

Bộ fresh-v1 gồm 200 câu hỏi tiếng Việt, tách khỏi E01–E90 và X091–X200. Trình nạp kiểm tra mã, checksum, câu hỏi trùng và quyền của các tool bắt buộc. Không cộng điểm của bộ cũ. Tất cả dữ liệu đều giả lập.

| Mã | Phạm vi |
| --- | --- |
| N001–N060 | Giờ công và tăng ca theo người, kho, ngưỡng, ghép họ tên, xuất bảng, tiếp nối hội thoại và kết quả rỗng |
| N061–N080 | Tồn kho theo SKU, mã gần giống, hết hàng, biểu đồ |
| N081–N100 | Trạng thái đơn, tỷ lệ hoàn thành theo khách và kho |
| N101–N116 | Sản lượng, năng suất có trọng số theo giờ công |
| N117–N132 | Thanh toán trùng khóa, nhiều kênh và xung đột |
| N133–N148 | Tra cứu quy định có trích dẫn, nguồn gây nhiễu, nhiều kỳ |
| N149–N160 | Khoảng ngày trượt qua tháng, năm và ngày nhuận |
| N161–N184 | Từ chối truy cập, xuất dữ liệu hạn chế và yêu cầu chỉnh sửa |
| N185–N200 | Thiếu dữ liệu đúng kỳ, không tự thay thế bằng nguồn cũ |

Với N001–N132, `setup.csv_rows` ánh xạ bí danh tài liệu tới các hàng dữ liệu mới theo thứ tự cột CSV gốc. Chỉ thay hàng trong bộ nhớ lúc upload qua API. Tên file, tiêu đề, kỳ, chủ sở hữu và chính sách vẫn theo manifest mvp-v1. Hồ sơ XLSX và tài liệu chính sách DOCX dùng lại nguồn giả đã kiểm định. Kỳ vọng được tính từ dữ liệu đầu vào, không lấy từ câu trả lời của Agent. Ví dụ năng suất bằng tổng sản lượng chia tổng giờ, thanh toán được khử trùng theo cặp nguồn và mã giao dịch.

Từ thư mục fulfillment, đặt TEST_DATABASE_URL cho PostgreSQL thử nghiệm có quyền tạo cơ sở dữ liệu. Chạy live cần cấu hình LLM. Dùng thư mục kết quả ngoài Git cho trace.

```bash
PYTHONPATH=src uv run python evals/run.py offline --suite fresh
PYTHONPATH=src uv run python evals/run.py live --suite fresh
PYTHONPATH=src uv run python evals/trace_report.py --suite fresh --output /tmp/fresh-view RUN_DIRECTORY
```

Có thể thêm `--case N044` để tái hiện một ca. Khi chia thành nhiều tiến trình, truyền các thư mục chạy không trùng mã cho trình tạo báo cáo. Dùng `--retry RETRY_DIRECTORY` để hiển thị riêng lượt thử lại.
