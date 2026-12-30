# Trợ lý báo cáo tài chính — nền tảng MVP

Nền tảng dữ liệu Fulfillment và hướng dẫn chạy nằm trong thư mục [fulfillment/](fulfillment/README.md).

README này mô tả prototype cũ, dùng `app.cli`, `app.ui` và `docker-compose.yml`. Nền tảng EDI M0 dùng `app/edi/` và `compose.edi.yaml` với database riêng. Xem [kế hoạch EDI M0](new-docs/docs/05-M0-FOUNDATION-REVIEW.md) và [hướng dẫn chạy EDI local](new-docs/docs/M0-RUNBOOK.md).

Bản triển khai ban đầu nhận CSV/XLSX theo hợp đồng và PDF FPT và Hòa Phát 2024 đã cấu hình trong `docs/DATA_CONTRACTS.md`, đưa các dòng vào hàng đợi duyệt PostgreSQL và trả lời câu hỏi tra cứu tiếng Việt từ dữ liệu đã duyệt. Đây chưa phải parser báo cáo tài chính bất kỳ hay Text-to-SQL; xem `docs/DECISIONS.md` và `docs/EVAL.md` về phạm vi và công việc còn lại.

## Cài đặt

Cần Python 3.10+, Docker Compose. Tại thư mục dự án:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
make up
make ui
make ingest FILE=data/synthetic/example.csv
make review
make ask Q='Doanh thu hợp nhất của ABC năm 2025'
make check
make eval
```

Mở giao diện tại `http://localhost:8501` sau khi chạy `make ui`. Giao diện cho phép nạp file, duyệt/sửa giá trị và tra cứu. Dữ liệu nạp từ file tải lên không lưu bản gốc tự động; giữ file để đối chiếu.

Câu hỏi phải theo mẫu `<chỉ tiêu> <hợp nhất|riêng lẻ> của <MÃ> năm <năm>`; các chỉ tiêu được hỗ trợ liệt kê trong `app/metrics.py`. Cổng PostgreSQL mặc định là 55432; nếu đổi `FINSIGHT_DB_PORT` thì cập nhật `DATABASE_URL` tương ứng.

`make review` liệt kê các dòng chờ duyệt. Duyệt một dòng sau khi đối chiếu file nguồn: `python -m app.cli approve ID --reviewer TEN`. Để sửa trước khi duyệt, thêm `--value SO` (đơn vị VND); hệ thống lưu giá trị cũ và mới trong lịch sử duyệt. Cần PostgreSQL đang chạy cho ingest, review và ask. `make check` không cần database hay API key.

Các file đầu vào là dữ liệu không tin cậy. Không tải lên dữ liệu nhạy cảm hoặc sử dụng kết quả cho quyết định tài chính khi chưa kiểm chứng nguồn và quy trình duyệt.
# agentic-data

Khảo sát PDF trước khi xây dựng parser: `python -m app.cli inspect-pdf data/raw/HPG-2024-annual.pdf`. Kết quả chỉ chỉ ra trang có text và tiêu đề có thể liên quan, chưa nạp hay trích số từ PDF. Xem [danh mục nguồn](docs/SOURCES.md).

Nạp mẫu PDF FPT đã tải: `make ingest FILE=data/raw/FPT-2024-annual.pdf`. Parser chỉ hỗ trợ đúng file theo hash; kết quả cần được đối chiếu trang PDF và duyệt thủ công. Xem `docs/DATA_CONTRACTS.md`.

Mẫu Hòa Phát: `make ingest FILE=data/raw/HPG-2024-annual.pdf`.
