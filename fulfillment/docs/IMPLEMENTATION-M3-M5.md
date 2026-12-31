# M3–M5 · Bản demo với dữ liệu giả

## M3 · Hội thoại

- Chế độ offline dùng quy tắc tiếng Việt. Chế độ live dùng một vòng lặp LangGraph với prompt [0.3.0](../versions/prompts/system/0.3.0/system.md). Backend xác định quyền, kỳ và các phép tính được hỗ trợ. Model có thể xem schema theo nguồn, chọn thứ tự lọc và ghép sau tổng hợp, quyết định dừng hoặc xuất file, vẽ biểu đồ theo điều kiện số dòng hoặc số nhóm.
- Từng bước chỉ cung cấp thao tác hợp lệ. Pydantic cấm trường thừa, kể cả với tool không có tham số. Nếu đề xuất sai tham số, lặp bước hoặc xin xuất sớm, backend loại đề xuất và cho sửa tối đa hai lần. Tool ngoài phạm vi bị chặn. Backend không đưa lại tham số bị loại vào context.
- Quan sát cho model chỉ chứa schema đã lọc, số lượng, định dạng hoặc trạng thái. Backend kiểm tra phiên bản nguồn quanh mỗi lần gọi model và trước khi trả kết quả. Model chọn câu trả lời trong tập câu có thể xác minh bằng kết quả. Nếu câu trả lời không khớp, backend trả câu an toàn. Bảng, dữ liệu biểu đồ và link tải do backend cung cấp.
- Tool đang bật chạy qua MCP stdio ở cả chế độ offline và live. Backend chỉ chuyển tham số đã kiểm quyền, rồi MCP server kiểm lại bằng Pydantic và policy. Trace dùng tên `mcp.<tool>` để nhận diện lượt thực thi. Xem [hợp đồng và kiểm thử MCP](mcp-agent/plan.md).
- `POST /api/v1/chat` nhận `message`, `conversation_id` dạng UUID và `source_id` tùy chọn để trả lời yêu cầu chọn nguồn. Khi cần chọn, gửi lại cùng câu hỏi và hội thoại với ID nằm trong `choices`. Nếu có nhiều nhóm nguồn mâu thuẫn, chọn lần lượt từng nhóm. Backend lưu lựa chọn theo loại dữ liệu và kỳ trong phạm vi câu hỏi đang xử lý, kiểm tra lại phiên bản nguồn trước khi trả kết quả. API trả trạng thái, dữ liệu, nguồn, trích dẫn, danh sách tool thực thi và URL tải nếu đã xuất.
- Phiên gắn với tài khoản và hội thoại. Câu nối tiếp như “Tiếp tục bảng vừa rồi…” dùng lại câu hỏi gần nhất còn quyền. `GET/PUT /api/v1/chat/preferences` đọc hoặc lưu `file_format` là `xlsx` hay `csv`. Chưa có màn hình mở lại lịch sử cũ. Bản ghi lưu câu hỏi và kết quả tại PostgreSQL. Worker dọn lượt phụ thuộc khi purge nguồn. Khi kho tệp báo lỗi xóa, worker hoãn thử lại tệp đó một phút và tiếp tục xử lý tệp khác. Thời hạn thử lại lưu trong bộ nhớ của từng worker và mất khi khởi động lại. Chưa có hạn lưu độc lập cho lịch sử.
- `GET /api/v1/chat/{turn_id}/download` yêu cầu đúng tài khoản, vai trò, phiên bản policy và phiên bản công bố còn hiệu lực. Khi gỡ hoặc khôi phục, bản xuất cũ mất hiệu lực.

## M4 · Dữ liệu và các phép tính

Upload theo [hợp đồng cột](../config/fields.csv). Demo dùng dữ liệu giả tháng 11/2026, gồm hai file thanh toán có giao dịch trùng. Mỗi loại có quyền đọc riêng. Mỗi phòng chỉ được upload bốn loại của mình. Các câu về lương theo nhóm và chi phí nhân công phải dùng trọn tháng, nhóm tối thiểu 5 nhân viên trong demo. Chưa có quy tắc phân bổ lợi nhuận theo khách hàng nên tool này vẫn tắt.

Chat tra cứu theo loại dữ liệu và kỳ khi đã xác định được phạm vi. Với báo cáo tăng ca, từng nguồn HR01 và HR02 được sử dụng phải phủ hết khoảng được hỏi theo `data_from` và `data_to`. Nếu chỉ có nguồn phủ một phần, API trả `insufficient_data`. Độ phủ theo khai báo không bảo đảm từng ca làm việc đã được ghi đầy đủ.

DOCX chia đoạn theo mục, dùng vector từ khóa băm 512 chiều và xếp hạng cosine trong pgvector. Chỉ trả dữ kiện trích được ở các mục có hỗ trợ, như thời hạn đổi ca. Cần kiểm tra thêm DOCX ngoài mẫu và các file có hình ảnh. Với số tiền 12 chữ số, bộ quét có thể chặn nhầm do giống CCCD. Bộ phân tích có thể không hiểu câu diễn đạt khác hoặc bỏ sót điều kiện ngoài mẫu. Cần thẩm định lại trước khi dùng dữ liệu thật.

## Đánh giá lập kế hoạch

Từ thư mục `fulfillment/`, đặt `TEST_DATABASE_URL` trỏ đến PostgreSQL thử nghiệm có quyền tạo database. Dùng dữ liệu giả. Chế độ live cần các biến `LLM_*` như khi chạy chat.

```sh
uv run python evals/planning.py fixed
uv run python evals/planning.py silent
uv run python evals/planning.py first
uv run python evals/planning.py live
```

Hai câu hỏi về biểu đồ và CSV được thử lần lượt trên một và nhiều nhóm hoặc dòng. Với cùng câu hỏi, bước tiếp theo phải thay đổi theo kết quả tổng hợp. Đối chứng `fixed` luôn đề xuất `analyze_request({})` của giao thức cũ. Đối chứng `silent` không đề xuất gì. Đối chứng `first` đọc schema và luôn chọn hành động đầu tiên, bỏ qua quan sát.

Trong `versions/eval-results/*-planning-*/planning.json`, `planning` chấm đề xuất và trace thực thi, cho phép có hoặc không có bước xem schema. `completion` kiểm tra kết quả và đọc lại CSV nếu có. Bốn ca này đo quyết định có điều kiện trong tập thao tác backend cho phép. Chúng chưa đo khả năng tự xây dựng truy vấn tùy ý. Chạy riêng E01–E90 để kiểm tra nghiệp vụ và quyền.

## M5 · Bằng chứng và giới hạn

- [Kết quả offline](../versions/eval-results/20261229T104413Z-offline-698c2cc5/report.json) và [thông tin lần chạy](../versions/eval-results/20261229T104413Z-offline-698c2cc5/metadata.json) dùng snapshot mvp-v1. Hai lần cuối đạt 90/90 và không có critical_ids. Bộ đề công khai đã dùng khi phát triển bộ nhận dạng, chưa đo khả năng tổng quát hóa. Không diễn giải đây là độ chính xác LLM.
- Adapter tạo phiên giả kiểm soát được, cô lập DB, nạp fixture qua API và dùng kho tệp giả. Đối chiếu nguồn, quyền, audit, trace, câu trả lời có cấu trúc, nội dung bản xuất và dữ liệu biểu đồ. Adapter không đưa đáp án vào Agent. Một lượt trung gian báo E50 vi phạm. Đã tái hiện cảnh báo giả do đuôi UUID gồm 12 chữ số và sửa bộ quét chỉ bỏ qua UUID đã xác minh. Không có bản phản hồi thô để kết luận nguyên nhân chắc chắn của lượt đó.
- `make sync-langfuse` đồng bộ prompt và bộ đề giả. `uv run python -m tools.experiment_sync RUN_ID` gửi riêng metadata trace gốc và điểm cho lượt đã chọn, ghi biên nhận `cloud.json`. Trạng thái submitted chỉ có nghĩa dịch vụ nhận yêu cầu. Trạng thái partial cần đối chiếu trước khi thử lại. Không gửi câu hỏi và kết quả ứng dụng qua luồng đồng bộ điểm. Các trace ứng dụng được worker gửi nếu đã cấu hình Cloud.
- Chưa xác minh đồng bộ Langfuse Cloud và chưa nghiệm thu đầy đủ T01–T16 trên mọi đường truy cập. Cần xác nhận ngưỡng tổng hợp, phạm vi DOCX và chính sách dữ liệu thật với chủ dự án.

## Đối chiếu MCP và Qwen ngày 30/12/2026

Commit `6529fa3` đạt 83/83 test qua `make check`, 90/90 ca offline và 90/90 ca live với Qwen. Mỗi báo cáo xác minh đủ 24 ca từ chối quyền. Metadata có trace thực thi cả 17 tool MCP đang bật.

- [Eval live](../versions/eval-results/20261230T110304Z-live-01128555/report.json) và [metadata live](../versions/eval-results/20261230T110304Z-live-01128555/metadata.json)
- [Eval offline](../versions/eval-results/20261230T110312Z-offline-b0ffb897/report.json) và [metadata offline](../versions/eval-results/20261230T110312Z-offline-b0ffb897/metadata.json)
- [Lượt live trước khi sửa E31, E32 và E62](../versions/eval-results/20261230T105002Z-live-b31cffc6/report.json) đạt 87/90. Trace xác nhận model gửi tham số ngoài schema trước khi tool thực thi. Tham số đó không đi vào MCP.

## Đối chiếu kiểm thử ngày 29/12/2026

`make check` đạt 64/64 test, không bỏ qua, Ruff và TypeScript đạt. Bộ chấm tự kiểm tra 797 điều kiện. Lượt chạy Agent riêng đạt 90/90 offline với mvp-v1, prompt 0.1.0, mã băm policy trong metadata. Thư mục làm việc không có mã commit Git. Đã thử nâng cấp và hạ cấp migration trên PostgreSQL riêng. Alembic cảnh báo khi đọc kiểu vector, nên kiểm tra thêm bằng thao tác lập chỉ mục và truy xuất thực tế.

Docker Compose với PostgreSQL và MinIO có 17 nguồn công bố thuộc 16 loại, 7 đoạn DOCX. [Kiểm tra Chrome](../tests/chat-browser.cjs) qua năm tài khoản đã thành công hai lần sau một lượt hết thời gian chờ phản hồi chat. Chưa xác định nguyên nhân lần chờ đó.

Bảng dưới ghi nhận những hành vi đã kiểm tra theo [đặc tả tích hợp](../evals/docs/06-TESTS.md). Một dòng có thể gồm nhiều kịch bản. Chưa tính điểm nghiệm thu trọn bộ T01–T16.

| Ca | Bằng chứng và phần còn thiếu |
| --- | --- |
| T01 | Kiểm tra phiên, quyền theo role, từ chối tool lạ với model giả lập. Chưa vét hết ma trận role × tool × trường. |
| T02 | Upload sai phòng cho 16 loại, kiểm tra sai cấu trúc XLSX và CSV. |
| T03 | Chặn dữ liệu nhạy cảm trong workbook và DOCX, gồm chữ số bị chia nhỏ trong bảng và phần đầu trang. |
| T04 | API kiểm tra hai cột, từ chối HR-B, duyệt từng cột và yêu cầu duyệt lại. Chưa chạy hết thao tác duyệt trên Chrome. |
| T05 | Kiểm tra tháng trước qua ranh giới tháng và múi giờ. Chưa mô phỏng toàn bộ lịch upload 02/12 trên UI. |
| T06 | Kiểm tra retry, công bố đồng thời, khôi phục trùng, xung đột thanh toán và nguồn mơ hồ. Chưa chạy đồng thời trên mọi kênh truy xuất. |
| T07 | Kiểm tra nội dung workbook qua API, chat Vận hành trả 36 và 32 giờ, tải Excel trên Chrome. |
| T08 | Thử yêu cầu CCCD, loại cá nhân khỏi KPI và truy cập trường cấm. Chưa kiểm tra mọi tổ hợp lọc và sắp xếp. |
| T09 | Kiểm tra ngưỡng 4 và 5 người, giới hạn trọn tháng, thiếu dữ liệu và quyền KPI của ba phòng. |
| T10 | Kiểm tra trích mục, nguồn cấm, gỡ, khôi phục và lập lại chỉ mục DOCX. |
| T11 | Kiểm tra tải gốc theo phòng, từ chối tải bản xuất của tài khoản khác. |
| T12 | Kiểm tra đồng nghiệp gỡ nguồn, link cũ, RAG, bảng dẫn xuất và câu hỏi nối tiếp sau khi gỡ. |
| T13 | Kiểm tra hạn khôi phục, purge, thử lại sau lỗi và job cũ chạy muộn. Chưa quan sát worker qua 30 ngày thực. |
| T14 | Kiểm tra audit, metadata được lọc và thử lại với Cloud giả lập. Chưa đối chiếu Cloud thật. |
| T15 | Từ chối lệnh xóa, đối chiếu số nguồn, kiểm tra cách ly tài khoản và hội thoại. Chưa xác minh payload với dịch vụ model thật. |
| T16 | Giả lập lỗi kho file, lỗi dọn và ngắt sau khi ghi chỉ mục DOCX. Xác nhận giao dịch rollback, catalog trống và retry cùng khóa chỉ công bố một nguồn. |
