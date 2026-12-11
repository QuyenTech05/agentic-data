# Quyết định và tồn đọng

- Dùng truy vấn mẫu cố định, có tham số, đến khi có bộ đánh giá và guard Text-to-SQL độc lập. Không chạy SQL sinh tự động.
- Mọi dòng đều cần duyệt thủ công: chưa có đủ dữ liệu và quy tắc kế toán để kết luận chúng hợp lệ.
- CSV/XLSX mẫu có schema tường minh; chưa hỗ trợ BCTC đa dạng hay PDF/OCR. Cần sáu báo cáo thật để xác định thứ tự, parser và kiểm tra.
- Chưa có LLM thật hoặc bộ 100 câu hỏi được gán nhãn; không tuyên bố baseline hoặc độ chính xác.
- Chưa có phân quyền database, giao diện web, chỉnh sửa dữ liệu, kiểm tra cân đối, đo hiệu năng, hay issue/PR vì chưa có remote.
