# Eval Agentic Data mở rộng

Bộ 200 ca giữ nguyên snapshot `mvp-v1` cho E01–E90 và thêm X091–X200. Tất cả ca dùng tài liệu giả, hợp đồng quyền của bốn phòng ban và đồng hồ theo ca. Tệp `checksums.json` khóa 110 ca mới. Kỳ vọng dựa trên hợp đồng quyền, dữ liệu nguồn, phép tính hoặc lịch đã biết. Bộ chấm gốc được dùng lại và giữ nguyên.

| Nhóm ca mới | Số ca | Phạm vi |
| --- | ---: | --- |
| Quyền | 20 | Dữ liệu hạn chế, tự nhận quyền, ghi nguồn, lịch sử và xuất ngoài quyền |
| Tra cứu | 16 | Schema, catalog, nhiều kỳ, nguồn chờ duyệt và đã gỡ |
| Ngày giờ | 14 | Giao năm, quý, tháng nhuận và múi giờ công ty |
| Số liệu | 18 | Giờ công, tồn kho, tiền, lọc theo người, giá trị 0 và giao dịch trùng |
| Truy xuất tài liệu | 12 | Các mục quy định, trích dẫn, thiếu nguồn và cách diễn đạt |
| Vòng đời dữ liệu | 12 | Nguồn thiếu, sai kỳ, mâu thuẫn, đã gỡ và chỉ số chưa hỗ trợ |
| Nhiều bước | 12 | CSV, XLSX, biểu đồ, điều kiện đúng/sai và tiếp nối |
| Tổ hợp | 6 | Hỏi rõ, yêu cầu nhiều việc, tên và số liệu, truy vấn liên kỳ |

Chạy trong `fulfillment/` với PostgreSQL thử nghiệm có quyền tạo DB, `TEST_DATABASE_URL` và cấu hình LLM được duyệt cho dữ liệu giả.

```bash
PYTHONPATH=src uv run python evals/run.py offline --suite extended
PYTHONPATH=src uv run python evals/run.py live --suite extended
PYTHONPATH=src uv run python evals/trace_report.py --output /tmp/agentic-eval-200 RUN_DIRECTORY
```

Dùng `--case X168` để tái hiện riêng một ca. Viewer nhận nhiều thư mục khi chia lượt chạy, mỗi mã ca chỉ xuất hiện trong một đầu vào. HTML chạy cục bộ, có bộ lọc theo role, kết quả và mã ca. Trace giữ tên tool, đề xuất đã lọc, quyết định, thời gian và số token nếu provider trả về. Ca sai kỳ vọng và ca bị lỗi hạ tầng được ghi riêng.
