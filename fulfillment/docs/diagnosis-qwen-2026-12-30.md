# Truy nguyên kết quả Qwen ngày 30/12/2026

Lượt [live 27/90](../versions/eval-results/20261229T170804Z-live-7abdf4e9/report.json) dùng qwen3.8-27b, mvp-v1. Đối chiếu [trace](../versions/eval-results/20261229T170804Z-live-7abdf4e9/metadata.json) và [quan sát](../versions/eval-results/20261229T170804Z-live-7abdf4e9/observed.jsonl) cho thấy 61 phản hồi sai đều là forbidden. Trong đó 53 ca cần trả dữ liệu, 5 ca thiếu dữ liệu, 1 xung đột, 1 nguồn mơ hồ và 1 chức năng chưa khả dụng. Hai ca thiếu quan sát.

| Trace trong lượt gốc | Trượt | Đạt với forbidden |
| --- | ---: | ---: |
| Chỉ gọi model | 54 | 18 |
| Model, get_schema, model | 7 | 4 |
| Có gọi KPI nhân công | 0 | 1 |
| Lỗi chuẩn bị | 2 | 0 |

4 ca thành công với dữ liệu là E20, E31, E41 và E84. Trace cũ không lưu dạng đề xuất tool của model hay việc vào hàm analyze. Hàm này có thể từ chối trước khi gọi tool. Vì vậy thiếu tool nghiệp vụ trong trace chưa đủ để quy từng ca cho một nguyên nhân.

## Thử lại có theo dõi

Chạy observe qua TestClient, PostgreSQL tạm và kho file trong bộ nhớ. Theo dõi tên tool, có hay không có đối số và việc vào analyze. Mỗi ca dưới đây chạy lại một lần với endpoint thật. Kết quả có thể thay đổi giữa các lượt.

| Ca | Quan sát mới |
| --- | --- |
| E01 | Model đề xuất inspect_schema và analyze_request cùng lượt. Harness dừng trước analyze, thiếu bản xuất. |
| E02 | Cùng dạng đề xuất như E01. Bộ chấm cho đạt vì trùng trạng thái từ chối dù chưa chạy analyze. |
| E14 | Model gọi analyze_request riêng và đạt. Lượt gốc trượt sau khi xem schema. |
| E89 | Sau xem schema, model gửi analyze_request có đối số. Lượt chuẩn bị bị từ chối. Runner đọc download_url và gặp KeyError trước bước thử quyền tài khoản khác. |
| E90 | Hai tool cùng lượt, analyze_request có đối số. Không tạo được kết quả trước đó, runner báo ValueError tại bước chuẩn bị lịch sử. |

## Đối chứng với model giả

Thay phản hồi factory.invoke_model trong tiến trình thử, giữ runner, API, dữ liệu, policy và bộ chấm chính thức. Dùng đồng hồ từng ca. Đây là thí nghiệm chẩn đoán độc lập với điểm live.

| Phản hồi mô phỏng | Kết quả |
| --- | --- |
| Luôn gọi analyze_request với đối số rỗng | 90 đạt |
| Không gọi tool | 22 đạt, 65 trượt, 3 lỗi chuẩn bị E80, E89, E90 |
| Hai tool cùng lượt trên 5 ca nêu trên | E02 đạt, E01 và E14 trượt, E89 và E90 lỗi chuẩn bị |
| Hai tool tách lượt, đối số rỗng | 5/5 đạt |

## Điểm cần sửa theo thứ tự

1. [Workflow](../src/workflows/chat.py#L84) dùng cùng trạng thái forbidden cho lỗi giao thức và quyết định từ chối. Phân biệt lý do trong trace và API. Hướng dẫn model gọi từng tool với đối số rỗng, cho phép sửa đề xuất trong giới hạn bước. Kiểm tra lại toàn bộ đề xuất trước thực thi. Không tự bỏ qua đối số lạ.
2. [Runner](../evals/run.py#L160) cần kiểm tra phản hồi chuẩn bị trước khi đọc trường, ghi nhận lỗi và trace từng lượt. Phân biệt ca bị chặn ở setup với ca đã chạy kiểm tra quyền.
3. [Bộ chấm](../versions/eval-datasets/mvp-v1/evals/evaluate.py#L51) cần bằng chứng từ backend về nơi quyết định từ chối. Kiểm thử hồi quy bằng model im lặng, gọi trùng, gửi đối số sai và gọi hợp lệ. Với 90 ca hiện có, một model luôn chuyển việc cho backend có thể đạt toàn bộ điểm. Cần thêm ca độc lập có yêu cầu chọn bước tiếp theo dựa trên quan sát để đo khả năng lập kế hoạch.
