# Quyết định và tồn đọng

- Dùng truy vấn mẫu cố định, có tham số, đến khi có bộ đánh giá và guard Text-to-SQL độc lập. Không chạy SQL sinh tự động.
- Mọi dòng đều cần duyệt thủ công: chưa có đủ dữ liệu và quy tắc kế toán để kết luận chúng hợp lệ.
- CSV/XLSX mẫu có schema tường minh. PDF chỉ hỗ trợ đúng hai báo cáo thường niên FPT và Hòa Phát 2024 theo hash và bố cục được xác định; chưa có parser PDF tổng quát hoặc OCR. Các mẫu khác còn cần phân tích và gán nhãn.
- Chưa có LLM thật hoặc bộ 100 câu hỏi được gán nhãn; không tuyên bố baseline hoặc độ chính xác.
- Giao diện Streamlit chạy cục bộ chưa có đăng nhập/phân quyền; chưa có phân quyền database, kiểm tra cân đối hay đo hiệu năng.
