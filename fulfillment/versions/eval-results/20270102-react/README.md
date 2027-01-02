# Đánh giá ReAct ngày 02/01/2027

Nemotron 3.5 Super VL, temperature 0, PostgreSQL riêng và dữ liệu giả mvp-extended-v1. Cả hai lượt chạy cùng mã ứng dụng và bộ chấm tại a3d3966. Commit 7c7990d chỉ sửa kiểm thử hạn mức. Hai tệp [song song](parallel.json) và [tuần tự](serial.json) lưu checksum, điểm và các phân vị. Không lưu trace thô.

| Chỉ số | Baseline ngày 02/01 | 4 tiến trình | Tuần tự |
| --- | ---: | ---: | ---: |
| Ca đạt theo bộ chấm gốc | — | 200/200 | 199/200 |
| Ca đạt và không có fallback ở cả hai lượt | — | 200 | 199 |
| Fallback câu cuối ở lượt chính | 54/109 | 0/114 | 0/113 |
| Fallback ở lượt chuẩn bị | — | 0/5 | 0/5 |
| p50 trên 122 lượt có phản hồi model | 5,71 s | 5,03 s | 4,65 s |
| p95 trên 122 lượt có phản hồi model | 24,18 s | 21,95 s | 22,58 s |
| Tỷ lệ lượt có thử lại | — | 10,66% | 12,30% |

Baseline lấy từ [#67](https://github.com/QuyenTech05/agentic-data/issues/67) và [#68](https://github.com/QuyenTech05/agentic-data/issues/68). Phân vị dùng thứ hạng gần nhất trên các mẫu gộp. Lượt có phản hồi model có ít nhất một phản hồi được ghi nhận, kể cả phản hồi cuối không gọi tool. Một lượt được tính thử lại nếu có bước với attempt lớn hơn 1 hoặc số yêu cầu HTTP vượt số lần gọi model. Điểm câu cuối chỉ tính quyết định accepted hoặc fallback cuối cùng của validate_answer. Chọn đúng một câu trong danh sách hợp lệ không đánh giá khả năng diễn giải tự do. Không tính lượt không có quyết định vào mẫu số.

## Độ trễ theo tác vụ

| Nhóm theo tool kỳ vọng | Số lượt | p95 4 tiến trình | p95 tuần tự |
| --- | ---: | ---: | ---: |
| Phân tích và các lượt còn lại | 87 | 18,47 s | 22,58 s |
| Tra tài liệu | 20 | 7,61 s | 6,31 s |
| Biểu đồ | 4 | 15,19 s | 19,48 s |
| Xuất tệp | 11 | 74,54 s | 38,66 s |

Ở tải 4 tiến trình, p95 giảm khoảng 9,2% so với baseline. Mốc tham khảo 15 giây cho phân tích vẫn chưa đạt. X192 mất 74,54 giây với 6 lần gọi model và 8 yêu cầu HTTP. p95 tổng thời gian gọi model mỗi lượt là 21,87 giây so với 18,24 mili giây cho MCP. Đây là các phân vị riêng, không cộng chúng để tính tổng. Độ trễ model bao gồm chi phí client và mạng. Mỗi cấu hình chạy một lượt, tốc độ nhà cung cấp có thể thay đổi.

## Cách tái hiện

Trong fulfillment, đặt TEST_DATABASE_URL cho máy chủ thử nghiệm có quyền tạo database và các biến LLM theo README. Chạy `PYTHONPATH=src uv run python evals/run.py live --suite extended` cho lượt tuần tự. Để chạy song song, lấy 200 mã theo thứ tự checked_extended_cases, chia theo vị trí modulo 4, chạy bốn lệnh đồng thời với các cờ `--case` tương ứng. Gộp metadata.cases và report.failures theo mã rồi gọi diagnostics một lần. Bộ biểu đồ dùng `PYTHONPATH=src uv run python -m evals.charts live --output /tmp/chart-eval` với thư mục mới. Kiểm thử UI dùng `APP_ORIGIN=http://localhost:3000 node tests/chart-browser.cjs` với Playwright trên NODE_PATH và Chrome trên CHROME_PATH. Chrome kiểm tra hai cột HN 14.000.000 và HCM 10.000.000 ở chiều rộng 390 và 1440 px bằng SSE giả lập E82.

## Kiểm tra sau khi sửa

- Hai lượt 200 ca đều đạt E22, X197, E35, E45, X181 và E82. Ba lượt bổ sung trên f3d2b01 cũng đạt đủ 6/6 mỗi lượt. JOIN trả E02 và E04, tổng TX001 là 700.000 VND, năng suất là 9 và dữ liệu xung đột báo TX001. E82 tạo đúng một biểu đồ. E55 và X168 đạt cả hai lượt đầy đủ.
- X161 là lỗi duy nhất ở lượt tuần tự. Model truyền tham số vào search_documents ba lần, backend chặn cả ba. Sau khi thêm hướng dẫn đối số rỗng ở cb38a14, X161 đạt 5/5 lần, trong đó một lần phải thử lại. E56, X162 và X165 cũng đạt khi kiểm tra lại. Không thay điểm 199/200 của lượt gốc.
- Bộ biểu đồ riêng có baseline 15/20 yêu cầu vẽ và 5/5 đối chứng. [Lượt tuần tự](charts.json) đạt 19/20 và 5/5, p50/p95 là 9,33/17,68 giây. C14 đề xuất filter_data sau khi tổng hợp. Sau khi cho phép lập kế hoạch lại mà không thực thi bộ lọc, [lượt 4 tiến trình](charts-repeat.json) trên f3d2b01 đạt 20/20 và 5/5, p50/p95 là 8,78/23,36 giây trên 20 yêu cầu vẽ. Mốc 20 giây chưa đạt ở lượt này. Hai tệp ghi trạng thái và danh sách lỗi theo mã.
- Không chạy lại trọn bộ 200 ca sau hai điều chỉnh riêng cho X161 và C14. Các lượt kiểm tra bổ sung không thay thế kết quả ban đầu. Toàn bộ dữ liệu là giả lập.
