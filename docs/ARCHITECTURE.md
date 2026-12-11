# Kiến trúc

Nạp: CLI → `ingest.parse` đọc CSV/XLSX theo mẫu hoặc `ingest.parse_pdf` đọc PDF FPT hoặc Hòa Phát theo profile cố định → `ingest.validate` kiểm tra giá trị và đơn vị → `ingest.load` lưu nguồn và hàng đợi duyệt trong một transaction. Bản này không dùng LLM để đọc số. Hash SHA-256 tránh nạp lại cùng nội dung. `trace` ghi từng bước vào runs/; lỗi được ghi và đưa lên caller.

Hỏi: CLI → `query.parse_question` tìm mã công ty, năm, tên chỉ tiêu từ từ điển nhỏ → `query.templates` thực thi SQL cố định có tham số, giới hạn kết quả → hiển thị từng nguồn. Truy vấn chỉ lấy dữ liệu đã duyệt. Nếu thiếu thông tin, nhiều chỉ tiêu, nhiều kỳ, hoặc có nhiều nguồn phù hợp, hệ thống từ chối kết luận và yêu cầu làm rõ.

PostgreSQL là kho lưu; chưa có tài khoản truy vấn riêng, Text-to-SQL, OCR, LLM hay pipeline eval thực tế. Không đưa đầu vào vào prompt hoặc thực thi SQL do người dùng/LLM tạo ra ở giai đoạn này.

`python -m app.cli inspect-pdf FILE` kiểm tra PDF theo từng trang: lượng text và dấu hiệu tiêu đề BCTC. Đây chỉ là heuristic khảo sát nguồn, không phải OCR hay parser số tổng quát; PDF hỗn hợp cần xem từng trang, không chỉ phân loại toàn file.

Giao diện Streamlit `app/ui.py` dùng lại pipeline và hàm duyệt/truy vấn của CLI. File tải lên được xử lý tạm thời; bản gốc không tự lưu, nút tải nguồn chỉ hiển thị khi file trong `data/raw/` hoặc `data/synthetic/` khớp hash. UI chỉ chạy cục bộ; chưa có đăng nhập hay phân quyền.
