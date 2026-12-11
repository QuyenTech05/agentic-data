# Đánh giá

`make eval` chạy 100 trường hợp tổng hợp được tạo có hệ thống (5 metric × 2 scope × 10 năm) và lưu báo cáo vào `runs/`. Phép đo chỉ kiểm tra parser câu hỏi theo mẫu cố định; các trường hợp có cấu trúc lặp lại nên không chứng minh hiểu ngôn ngữ tự nhiên. Không đo LLM, SQL, nguồn, trích xuất, hay độ chính xác trên báo cáo thực. Có thể chạy `python -m eval.run_eval --output-dir THU_MUC` để lưu báo cáo nơi khác.

Chưa có golden set được gán nhãn độc lập, baseline báo cáo thật hay đánh giá LLM thật. Cần thu thập sáu báo cáo, gán nhãn độc lập khoảng 10 chỉ tiêu mỗi báo cáo, xây dựng 100 câu hỏi và đáp án độc lập, rồi đo extraction, execution accuracy và SQL safety trước khi thay đổi prompt/model. Không sửa golden chỉ để làm test đạt.
