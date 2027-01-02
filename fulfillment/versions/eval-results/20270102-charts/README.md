# Biểu đồ qua API ngày 02/01/2027

**Nemotron tạo đúng 15/20 biểu đồ ở lượt đầu.** Cả 5 ca còn lại trả invalid_tool_call, không sinh biểu đồ. Năm ca đối chứng không cần biểu đồ đều đạt. Đối chứng offline đạt 25/25 trên cùng fixture. Không cộng kết quả chạy lại vào lượt đầu.

- [Câu hỏi và đáp án](../../eval-datasets/charts-v1/cases.jsonl) lấy số liệu từ [fixture giả](../../eval-datasets/mvp-v1/evals/fixtures). Đồng hồ cố định ở 09 giờ ngày 15/12/2026, múi giờ Việt Nam.
- [Kết quả theo mã ca](results.csv) ghi part0–part3 cho bốn tiến trình chính, retryA và retryB cho hai tiến trình chạy lại. response_count chỉ tính lượt chính. setup_response_count tính lượt chuẩn bị hội thoại. Trường validation ghi quyết định kiểm tra câu trả lời.
- Runtime 2de0a0f, Python 3.12, TestClient, PostgreSQL 16 riêng và MCP stdio. Model nemotron-3.5-super-vl qua API tương thích OpenAI, temperature 0. Cả 20 yêu cầu biểu đồ đều nhận phản hồi từ model. Lượt đầu có 85 phản hồi HTTP 200 gồm 76 cho biểu đồ, 4 cho lượt chuẩn bị và 5 cho C21. Tổng cộng 152.223 token. Chạy lại 6 ca có 25 phản hồi HTTP 200 và 44.045 token. Đã đối chiếu tên model, ID phản hồi và usage trong log cục bộ. Không đưa log thô vào Git.
- Trên 20 yêu cầu vẽ, p50 là 9,40 giây và p95 là 16,71 giây (phần tử thứ 19 khi sắp tăng dần). Tính cả ca thất bại, chỉ tính lượt hỏi chính. Có kiểm thử khác chạy đồng thời. Đây là số đo API trong môi trường thử nghiệm. Chưa kiểm tra hiển thị trên trình duyệt.

## Kịch bản

| Ca | Phạm vi và điều kiện |
| --- | --- |
| C01–C03 | Ngân sách FI02 theo kho, tháng trước, lọc HCM và ba vai trò. C01 lặp nguyên văn E82. |
| C04–C07 | Giờ tăng ca, giờ công, lọc kho và nhân viên. HR02 có 49 ngày công ở HN và 20 tại HCM, mỗi dòng 10 giờ công, 2 giờ tăng ca. |
| C08–C11 | Tồn kho theo SKU, giá trị 0, kỳ tháng 10 và tháng 11. |
| C12–C14 | Đếm đơn hoàn thành hoặc nhóm theo trạng thái, có và không lọc kho. |
| C15–C17 | Tỷ lệ hoàn thành, kiểm tra cả tử số, mẫu số và phần trăm. C2 tại HN là 4/6, kho không có đơn hoàn thành là 0/2. |
| C18–C20 | Điều kiện đủ hai kho và hai hội thoại tiếp nối từ bảng tổng hợp. |
| C21–C25 | Chỉ trả bảng khi thiếu nhóm, loại tròn chưa hỗ trợ, thiếu ngữ cảnh, lương cá nhân ngoài quyền và sai kỳ dữ liệu. C21 dùng câu dự phòng, mất 29,40 giây. C22–C25 do backend xử lý. |

Bộ chấm so khớp status, data, chart, nguồn, audit và tool. Biểu đồ phải có chart=bar và đúng chuỗi số, không có tệp tải, chỉ thực thi mcp.generate_chart thành công đúng một lần. Với đối chứng, yêu cầu không tạo biểu đồ. Không chấm ngữ nghĩa từng câu diễn giải.

## Chẩn đoán từ trace

Cả năm lỗi xảy ra sau khi đã truy vấn hoặc tổng hợp, trước khi MCP vẽ. Bộ kiểm soát pre_tool loại đề xuất sai. Cột rejections liệt kê cả những đề xuất bị loại rồi phục hồi. [Issue #66](https://github.com/QuyenTech05/agentic-data/issues/66) theo dõi lỗi này.

| Ca | Lượt đầu sau bước lấy số liệu | Chạy lại |
| --- | --- | --- |
| C03 | Đề xuất get_schema sau query_data | Sai, lặp query_data |
| C04 | Đề xuất query_data sau aggregate_data | Sai |
| C05 | Đề xuất lại aggregate_data rồi filter_data | Sai |
| C08 | Lặp query_data ba lần | Đạt |
| C14 | Đề xuất filter_data sau aggregate_data | Sai, lặp aggregate_data |

C01 đạt cả hai lượt dù E82 từng sai. C16, C19 và C20 bị từ chối tham số generate_chart lần đầu rồi vẫn hoàn thành ở lượt chính. Không có bằng chứng năm ca lỗi bị chặn do hạn mức API.

## Chạy lại

Từ fulfillment với môi trường uv đã đồng bộ, TEST_DATABASE_URL trỏ PostgreSQL thử nghiệm có quyền tạo DB. Dùng thư mục đầu ra mới mỗi lần. Chế độ live cần cấu hình LLM trong môi trường của tiến trình. Không đưa khóa vào lệnh hoặc log.

```bash
uv run python -m evals.charts offline --output ../runs/charts-offline
uv run python -m evals.charts live --output ../runs/charts-live
uv run python -m evals.charts live --case C03 --case C08 --output ../runs/charts-repeat
```

Mỗi lệnh chạy tuần tự các ca được chọn. Để chia bốn phần như lượt đầu, nhóm các ca theo phần dư của (số thứ tự − 1) chia 4, chạy từng nhóm với --case và thư mục riêng. Xem charts.jsonl theo id và thứ tự steps.sequence. Runner ghi trace ứng dụng, không ghi HTTP thô. Mã thoát khác 0 nếu có ca fail hoặc blocked.
