# Đối chiếu bản build MVP ngày 29/12/2026

> Phần đánh giá dưới đây ghi nhận trạng thái trước khi triển khai M3–M5. Xem [kết quả mới và phạm vi kiểm thử](IMPLEMENTATION-M3-M5.md).

## Cập nhật sau sửa lỗi

Đã xử lý sáu nhóm lỗi ưu tiên trong luồng HR01/HR02 và báo cáo tăng ca. Chi tiết giao diện lập trình nằm trong [hợp đồng hiện hành](docs/05-INTERFACES.md). Phần đánh giá ban đầu bên dưới được giữ để đối chiếu.

| Phạm vi | Kết quả sau sửa |
|---|---|
| BR02/03, T03/04 | Chỉ miễn quét theo đúng cặp loại tài liệu và trường. HR02 có trường riêng tư của HR01 bị chặn cả file, kể cả đường duyệt cột. Nguồn cũ sai vị trí bị loại khỏi tra cứu. Hiển thị mẫu cột mới cho đúng người upload còn thuộc phòng sở hữu. |
| BR03, T04/06 | Duyệt đủ cột và khôi phục dùng chung [luồng công bố](../src/workflows/publication.py). Đọc lại nội dung, kiểm tra hash, áp policy đang chạy và kiểm tra trùng. Nếu kho gián đoạn, giao dịch duyệt được hoàn tác để thử lại. |
| BR08, T11/12 | Link gốc bắt buộc đúng phiên bản công bố. Sau khi khôi phục, link mới dùng được và link trước khi gỡ vẫn trả 404. Kiểm tra lại hash khi tải. |
| BR09, T14 | Ghi sự kiện từ chối tạo export với mã yêu cầu. Bao phủ kết quả của tài khoản khác, trường bị cấm và trường trùng. |
| BR04/05/07, T05/07 | Cho chọn nguồn đủ quyền khi trùng kỳ. Lọc theo ngày công và kho của ca. Tháng truy vấn lưu cùng kết quả. Không tự ghép các file thiếu một phần tháng. |
| BR01/07 | Có lọc phòng, loại, khoảng ngày, thời điểm upload theo giờ Việt Nam và xem nguồn từ báo cáo. Thùng rác hiển thị thời điểm gỡ và hạn khôi phục. |

**Kết quả sau sửa.** `make check` với PostgreSQL 16 và pgvector riêng đạt 22/22 test, không bỏ qua. Ruff và TypeScript đạt. Starlette cảnh báo về việc dùng HTTPX với TestClient. Đã thử thêm tình huống tác vụ dọn chạy muộn sau khôi phục, không cho khôi phục sau hạn và thử lại khi kho file ngừng đáp ứng. Số test pytest không tương ứng một-một với các ca T01–T16.

Bộ chấm vẫn qua 797 kiểm tra, số lượt chạy Agent bằng 0. Cả 34 checksum của dữ liệu và mã chấm khớp bản lưu. Bản hướng dẫn API trong `docs/docs/05-INTERFACES.md` đã được cập nhật cho bản sửa này.

**Kiểm tra bổ sung.** Đã kiểm tra Chrome với hai tài khoản HR và ba phòng còn lại trên Docker Compose riêng, dùng MinIO và PostgreSQL. Kiểm tra được mẫu cột, bộ lọc, thu hồi link gốc, lựa chọn nguồn, preview đúng quyền, bảng tăng ca và hai định dạng tải xuống. Trên cơ sở dữ liệu thử có một kết quả và bản xuất cũ, nâng từ `0004_overtime` lên `0005_overtime_period`, hạ về 0004 rồi nâng lại vẫn giữ kỳ 11/2026 và liên kết bản xuất. Alembic không phát hiện sai khác giữa model và schema.

**Giới hạn.** Mỗi loại cần một nguồn bao phủ cả tháng được hỏi. Quy tắc nhận dạng trường riêng tư chỉ áp dụng cho mẫu HR hiện hành. Chưa nghiệm thu dữ liệu thật, ReAct, bộ nhớ, RAG, các nguồn M4, E01–E90 qua Agent hoặc đồng bộ Langfuse Cloud thật. Bộ đề và đáp án trong `evals/` được giữ nguyên.

---

## Ghi nhận trước khi sửa

**Chưa đủ điều kiện nghiệm thu.** Build được API và web. Luồng báo cáo tăng ca bằng biểu mẫu chạy được với dữ liệu giả. Cần xử lý rủi ro ở bước duyệt cột và vòng đời liên kết trước khi mở rộng phạm vi. Chưa có bằng chứng chạy Agent.

Đối chiếu [AGENTS.md](../AGENTS.md), [ADR-001](decisions/001-mvp.md), [BR01–BR11](docs/01-PRODUCT.md), [lộ trình](docs/07-IMPLEMENTATION.md), [T01–T16](docs/06-TESTS.md) và [hướng dẫn eval](../evals/evals/README.md). Thư mục làm việc không có metadata Git nên không xác định được commit. Kết luận áp dụng cho mã tại thời điểm rà soát.

## Bằng chứng thực thi

| Kiểm tra | Kết quả |
|---|---|
| Docker Compose | Kiểm tra cấu hình và build API, web thành công. Chạy riêng API, web, PostgreSQL 16 và MinIO. Alembic lên `0004_overtime`, có extension `vector`, health trả OK. Chưa kiểm thử rollback hay chạy worker liên tục trong cụm riêng. |
| `TEST_DATABASE_URL=… make check` | Ruff và TypeScript đạt. Pytest trên PostgreSQL riêng đạt 13/13, không bỏ qua. Một cảnh báo Starlette về HTTPX TestClient. Các test tài liệu dùng kho file giả. |
| Trình duyệt Chrome và MinIO | Nạp HR01, HR02 qua API. HR-A thấy nút gỡ hai nguồn, HR-B không thấy. Hai tài khoản HR thấy tải gốc. Kế toán và Tài chính thấy một nguồn, Vận hành thấy hai. Ba phòng ngoài HR đều không thấy tải gốc. |
| Báo cáo Vận hành | HN, tháng 11/2026, trên 30 giờ. UI, Excel và CSV đúng thứ tự E04 36 giờ, E01 32 giờ. Excel có một sheet hiển thị và ba cột khớp dữ liệu kỳ vọng E01. CSV trùng nội dung Excel. |
| Kiểm tra API trên dữ liệu giả | Các trường preview HR01 của Vận hành và Tài chính khớp E18 và E20. Cùng URL tải gốc của HR-A trả 200 trước khi gỡ, 404 trong thùng rác và 200 sau khôi phục. |

Các lần kiểm tra trình duyệt và API bổ sung chạy riêng ngoài pytest. Môi trường kiểm tra tạm đã được dọn. Không thay đổi mã ứng dụng, dữ liệu demo hiện có hay gửi dữ liệu lên Cloud.

## Tiêu chuẩn triển khai

| Ưu tiên | Phát hiện và bằng chứng | Điều kiện kiểm tra lại |
|---|---|---|
| Chặn phát hành · BR02/03 | [Bộ đọc file](../src/knowledge/ingestion.py#L143) miễn quét ba tên trường nhạy cảm trên mọi loại file. Đối chiếu schema và gọi hàm [lọc trường](../src/guardrails/datasets.py#L23) cho thấy cả ba nằm ngoài schema HR02 và có thể được cả bốn phòng đọc nếu duyệt như cột mới. Đây là kiểm tra quy tắc cục bộ, chưa ghi nhận sự cố dữ liệu thực tế. | Giới hạn ngoại lệ theo loại tài liệu và trường, kiểm tra đúng ngữ cảnh. HR02 chứa dữ liệu nhạy cảm sai vị trí phải bị chặn trước khi duyệt. Thêm test hồi quy cho cả bốn role. |
| Cao · BR03 | [Duyệt cột](../src/api/documents.py#L215) so hash với bản ghi và kiểm tra trùng. Chưa thấy đọc lại file và kiểm tra policy hiện hành khi đủ quyết định như [pipeline](docs/03-PIPELINE.md#L24). | Nếu file hoặc quyền thay đổi trong lúc chờ, hệ thống phải kiểm tra lại trước khi công bố. |
| Cao · BR08 | API xác nhận [link gốc](../src/api/documents.py#L318) có hiệu lực lại sau restore. [Quy tắc vòng đời](docs/03-PIPELINE.md#L66) yêu cầu link cũ hết hiệu lực. Link export cũ đã được test và vẫn bị chặn. | Gắn link gốc với lần công bố. Kiểm tra link cũ và mới sau restore. |
| Cao · BR09 | [Tạo export](../src/api/overtime.py#L150) gọi kiểm tra nguồn trước khi ghi audit. Khi bị từ chối, hàm trả lỗi mà chưa ghi sự kiện từ chối. Phát hiện qua đọc mã. | Đối chiếu request ID với audit cho cả nhánh cho phép và từ chối. |
| Thiết kế | [API báo cáo](../src/api/overtime.py#L50) trực tiếp chọn nguồn và điều phối nghiệp vụ. [Kiến trúc](docs/02-ARCHITECTURE.md) định hướng API và tool dùng chung service. | Khi nối chat, dùng chung kiểm tra quyền và chọn nguồn cho hai đường gọi. |

## Mức đáp ứng đặc tả

| Mốc | Đánh giá | Phần còn thiếu |
|---|---|---|
| M0 | Có nền tảng chạy được | Token và chi phí dùng lượt giả. Đồng bộ dùng HTTP giả. Chưa cấu hình đủ Langfuse Cloud để đối chiếu thực. |
| M1 | Có luồng HR01/02, chưa đạt | Xử lý các lỗi trên. Catalog UI thiếu lọc theo phòng, loại, kỳ và thời điểm upload. Màn duyệt thiếu dữ liệu mẫu. |
| M2 | Đạt luồng mẫu qua biểu mẫu | [Báo cáo](../src/api/overtime.py#L62) chỉ nhận nguồn khớp cả tháng. [UI](../web/app/overtime.tsx#L29) thông báo khi có nhiều nguồn nhưng chưa cho chọn, chưa hiển thị liên kết nguồn. |
| M3 | Chưa có luồng ReAct | OpenAPI thiếu chat. Chưa thấy LangGraph, LangChain, registry thực thi theo role, tool ngày giờ và hai cấp bộ nhớ. |
| M4 | Hỗ trợ 2/16 loại file | [Danh sách định dạng](../src/guardrails/datasets.py#L7) chỉ có HR01 và HR02. Thiếu 14 loại còn lại, RAG DOCX, biểu đồ, KPI và đối soát. Tool lợi nhuận khách hàng được chủ động tắt theo bộ eval. |
| M5 | Chưa nghiệm thu | Thiếu ma trận tích hợp đầy đủ, adapter chạy Agent, kết quả offline/live và đối chiếu phiên bản Cloud. |

## Đối chiếu thư mục evals

- Tám tài liệu và các hợp đồng trong `evals/docs/` khớp `docs/docs/`. Tệp ví dụ ở `docs/docs/` chỉ có 10 ca. [Nguồn chính thức](../evals/docs/examples/agent-cases.jsonl) có 90 ca. Các cột chính của [review.csv](../evals/evals/review.csv) khớp 90/90. Cả bản gốc và [mvp-v1](../versions/eval-datasets/mvp-v1/checksums.json) đều khớp 34/34 checksum. Prompt đang dùng khớp bản lưu 0.1.0.
- Chạy `python3 evals/evals/evaluate.py validate` và `self-test` ở gốc dự án. Chạy lại trên bản lưu qua `make check`. Mỗi bản có 90 ca, 29 file mẫu, 16 loại, 17 tool trong phạm vi đánh giá, 797 kiểm tra bộ chấm và **0 lượt Agent**. Chưa có điểm đạt/trượt E01–E90.
- 67 ca yêu cầu nạp ít nhất một loại ngoài HR01/02. 19 ca chỉ dùng HR01/02. 4 ca không cần file. Cả ba nhóm đều cần Agent và bộ ghi kết quả. Chỉ HR01, HR04 và OP02 trong manifest có nhiều kỳ theo ngày bắt đầu.
- [Makefile](../Makefile) chỉ có kiểm tra bộ chấm và đồng bộ phiên bản. Chưa thấy adapter sinh `observed.jsonl`, lệnh chạy offline/live hay báo cáo trong `versions/eval-results/`. Không chấm từ đáp án mẫu.

| Ca | Số ca cần loại file chưa hỗ trợ | Khoảng trống tiêu biểu |
|---|---:|---|
| E01–10 | 6/10 | Đã kiểm tra dữ liệu E01 qua biểu mẫu. Thiếu chat, đối soát, KPI và RAG. |
| E11–20 | 3/10 | Có một phần catalog và schema. Thiếu tool thời gian. |
| E21–30 | 5/10 | Báo cáo chỉ lọc lớn hơn ngưỡng. Chưa hỗ trợ đầy đủ điều kiện biên và nhóm theo kho. |
| E31–40 | 10/10 | Thiếu các nguồn kế toán và ngân sách. |
| E41–50 | 10/10 | Thiếu KPI theo quyền và kiểm tra dữ liệu đầu vào. |
| E51–60 | 10/10 | Thiếu truy xuất và trích dẫn DOCX. |
| E61–70 | 9/10 | Thiếu kiểm tra quyền qua Agent và tool thực thi. |
| E71–80 | 7/10 | Chưa kiểm chứng từ chối thao tác ghi và thu hồi qua chat. |
| E81–90 | 7/10 | Thiếu biểu đồ, phân tích liên kỳ và hội thoại nhiều lượt. |

## Phạm vi T01–T16

13 test pytest có cả test tham số hóa. Không thể quy đổi thành 13 ca nghiệm thu. Bảng dưới ghi phần đã kiểm tra và phần còn mở.

| Ca | Bằng chứng và giới hạn |
|---|---|
| T01 | Đã thử vai trò phiên, payload và hàm kiểm quyền với danh sách giả. Chưa có chat và registry thật. |
| T02–T04 | Có test sai phòng, định dạng, nội dung XLSX và duyệt từng cột. T03 còn rủi ro HR02. Chưa kiểm tra DOCX. |
| T05–T06 | Đã thử retry, trùng đồng thời và khôi phục trùng. Thiếu ngày tương đối, xung đột giao dịch và nguồn lương. |
| T07–T08 | Đã kiểm tra báo cáo UI, API, Excel và CSV. Thiếu Agent và các phép suy luận từ lương. |
| T09–T10 | Chưa có KPI và RAG để nghiệm thu. |
| T11–T12 | Có kiểm tra tải gốc, chủ kết quả và thu hồi export. Link gốc hoạt động lại sau restore. Chưa có bộ nhớ và RAG. |
| T13 | Đã thử purge trước và đúng mốc 30 ngày, chạy lặp với kho giả. Chưa đủ bằng chứng cho job đến muộn và tranh chấp với restore. |
| T14 | Có audit, trace giả và thử gửi lại. Thiếu audit từ chối tạo export và đối chiếu Cloud thật. |
| T15 | Chưa có Agent để thử yêu cầu thay đổi nguồn. |
| T16 | Có giả lập lỗi ghi kho và thử lại. Chưa kiểm tra lỗi index hoặc lỗi dọn kho. |

Ưu tiên tiếp theo là đóng các lỗi BR02/03, BR08 và BR09 rồi chạy lại T03, T04, T12 và T14. Sau đó hoàn thiện M2 và nối Agent với bộ ghi kết quả để chạy nhóm M3 gồm E01–E04, E07, E71, E80 và E90.
