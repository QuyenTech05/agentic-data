# Tier 2 — Tra cứu đơn giản, đo chi phí và cache schema

**Cập nhật ngày 31/12/2026.** Đọc tài liệu này trước [Tier 3](TIER3-AUDIT-RATE-LIMIT-AB.md). Nhánh triển khai có định tuyến, đo đối chứng và cache schema có thể bật thử nghiệm.

## Triển khai và kết quả đo cache

- `DISCOVERY_ROUTING_ENABLED` giữ cách chọn đường tra cứu từ #35. Tắt cờ để đưa các câu tra cứu về Planner. Yêu cầu chung chung “Cột nào?” hỏi lại tên bảng.
- `SCHEMA_CACHE_TTL_SECONDS` nhận `0`, `60` hoặc `120`. Mặc định `0`. Cache giới hạn bằng `SCHEMA_CACHE_CAPACITY`. Mỗi worker lấy lại phiên, quyền và metadata công bố từ PostgreSQL. Khóa có tài khoản, role, mục đích, kỳ, nguồn, phiên bản công bố, cột và chính sách. Danh sách cột đã lọc là dữ liệu duy nhất được giữ. Khi hit, MCP, Post-Tool và kiểm tra nguồn cuối vẫn chạy.
- Đo E19 với `qwen3.8-27b` trên bốn cấu hình. Cả bốn cấu hình đạt. Planner gọi model hai lần. Ba cấu hình có rubric gọi model 0 lần. Đo thêm 12 request ấm mỗi cấu hình cache với cùng phiên và nguồn. Mỗi TTL trúng 12/12. p95 API lần lượt là 24,9 ms khi tắt cache, 47,3 ms ở 60 giây và 45,2 ms ở 120 giây. Giữ cache tắt mặc định theo mẫu đo hiện có. Chưa có giá model để tính chi phí và chưa có so sánh toàn bộ E01–E90 với model thật.

Chạy lại trong `fulfillment/` với `TEST_DATABASE_URL` trỏ vào PostgreSQL thử nghiệm có quyền tạo DB và cấu hình `LLM_*` của môi trường eval.

```bash
PYTHONPATH=src uv run python evals/compare.py routing --case E19 --warm-schema-requests 12
```

Bỏ `--case E19` để chấm toàn bộ bộ dữ liệu. `comparison.json` dưới `versions/eval-results/` có số mẫu, p50/p95/p99, lượt chuẩn bị và lượt chính, token và chi phí quan sát được, fallback và tình trạng cache. Cold probe và mẫu warm được báo riêng. Bản tổng hợp đã lọc nằm ở `fulfillment/versions/eval-results/20261231-tier2-tier3-verification/comparison-summary.json`.

## Kết quả xử lý ưu tiên

- Dùng `main` tại `b513b5c` làm mốc triển khai trên worktree `/DATA/tmp/agentic-discovery-main`, nhánh `fix/discovery-routing-and-eval-mime`. Lỗi `Outcome.SUCCESS` đã tái hiện ở cả ba ca trên `master`. Nhánh triển khai dùng Planner theo bước của `main`.
- [#36](https://github.com/QuyenTech05/agentic-data/issues/36#issuecomment-8247498353) xác nhận HR03 bị từ chối với `invalid_format` khi runner gửi XLSX dưới MIME `application/octet-stream`. Runner dùng lại `knowledge.ingestion.MIMES`. Bộ E01–E90 offline đạt 90/90, 0 ca bị chặn.
- [#35](https://github.com/QuyenTech05/agentic-data/issues/35#issuecomment-8247519729) bổ sung nhánh tra cứu rõ ràng sau Pre-Agent qua Scope và MCP, kèm trace `route.discovery.<tool>`. Đặt `DISCOVERY_ROUTING_ENABLED=false` để quay về Planner cho cả ca tra cứu.
- Đối chứng E01–E90 với model giả đạt 90/90 ở cả hai cấu hình. Tổng lượt gọi, tính cả bước chuẩn bị, giảm từ 144 xuống 142 (1,4%). Chỉ E19 đổi đường xử lý trong bộ câu hỏi đóng băng. Kết quả chưa xác nhận mức giảm 30–50% trên toàn bộ yêu cầu.
- Đo riêng E19 với `qwen3.8-27b` và fixture giả. Cả 6 lượt đều đạt. Mỗi cấu hình có 3 lượt. Số lần gọi model giảm từ 2 xuống 0 mỗi lượt, độ trễ trung vị từ 7,20 giây xuống 0,92 giây. Hai lượt Planner có số liệu token dùng 1.086 token đầu vào mỗi lượt và lần lượt 412, 363 token đầu ra. Nhánh tra cứu dùng 0 token model. Chưa có số liệu chi phí hoặc đối chứng toàn bộ E01–E90 với model thật. Báo cáo trong worktree tại `fulfillment/versions/eval-results/20261231-e19-paired-qwen3.8-27b/report.json`.
- Bộ kiểm thử trên PostgreSQL đạt 114/114, gồm đối chứng ba câu tra cứu qua API và MCP với cả bốn role, kiểm tra E19 và ca hồi quy MIME.
- Hai issue còn mở để theo dõi tích hợp.

## 1. Mốc đối chiếu cho phiên mới

| Mốc | Đã kiểm tra | Ý nghĩa khi tiếp tục |
|---|---|---|
| `master` cục bộ tại `8377f77`, mã trong `src/` | `3ac4357` thêm `classify_intent`, `6a75a58` ghi tóm tắt, `4df5e88` sửa MIME của fixture, `8377f77` ghi kết quả Tier 1 | [Tài liệu Tier 1](TIER1-FIXTURE-FIX.md) ghi 83/83. Kết quả này thuộc nhánh cục bộ. |
| [main tại b513b5c](https://github.com/QuyenTech05/agentic-data/tree/b513b5c/fulfillment), mã trong `fulfillment/src/` | Đã có [PR #32](https://github.com/QuyenTech05/agentic-data/pull/32) với Planner theo bước. Chưa có `classify_intent` của nhánh cục bộ. Runner vẫn gọi `mimetypes.guess_type`. | Đã chốt làm mốc cho #35 và #36. Lượt kiểm tra trước của PR ghi 108 test và 90/90 live. Hai PR tài liệu sau đó không đổi cây `fulfillment/`. |
| [Quyết định D00–D20](https://github.com/QuyenTech05/agentic-data/blob/b513b5c/docs/DECISION-LOG-AGENTIC-DATA-FLOW-2026-12-31.md) và [Product Brief](https://github.com/QuyenTech05/agentic-data/blob/b513b5c/docs/PRODUCT-BRIEF-AGENTIC-DATA-2026-12-31.md) | D03 giới hạn rubric ở tra cứu đơn giản. D13 ưu tiên audit tối thiểu trước eval. | D00 yêu cầu trao đổi với Kenneth trước khi viết mã. Đã chốt giữ Planner hiện tại khi xử lý #35 và sửa #36 nếu tái hiện. |

[Phân tích cũ](AGENT-FLOW-ANALYSIS.md) và [tóm tắt intent](IMPLEMENTATION-INTENT-CLASSIFICATION.md) cung cấp bối cảnh cho nhánh cục bộ. Chưa có số đo xác nhận giảm 30–50% lượt gọi model hoặc độ trễ dưới 100 ms. Không dùng chúng làm đường cơ sở.

### Cách đối chiếu lại mốc gốc

Chạy ở gốc repo để đối chiếu trước khi chọn cây mã. Các đường dẫn kỹ thuật bên dưới được tính từ thư mục sản phẩm, tức `fulfillment/` trên main.

```bash
git status --short --branch
git fetch origin main
git log -1 --oneline origin/main
git diff --stat b513b5c origin/main -- fulfillment docs
git show origin/main:fulfillment/src/workflows/chat.py
git show origin/main:fulfillment/evals/run.py | grep -nE 'guess_type|fixture_status|missing_model'
gh issue view 35
gh issue view 36
```

- Trên master, `run_agent` với role HR và provider `openai` dừng trước MCP ở cả ba câu “Hồ sơ có cột nào?”, “Mã loại bảng?” và “Liệt kê file tháng 11/2026”. Nhánh `plan` gán `Outcome.SUCCESS`, còn `src/tools/telemetry.py` định nghĩa `OK`, `FAILED`, `DENIED`. Provider offline bỏ qua đoạn này. Trên nhánh sửa #35, ba câu đã được đưa vào bộ test gọi qua API và MCP.
- Trên master, `list_documents` truyền `start=None, end=None` và tự xây danh sách ngoài `Scope`. Trên nhánh sửa #35, ca tra cứu tháng 11 kiểm tra dữ liệu tháng 10 bị loại và kết quả khớp quyền của từng role.
- Trên mốc `main` ban đầu, fixture HR03 tái hiện `fixture_status` khi host nhận XLSX là `application/octet-stream`. Ca hồi quy xác minh API vẫn từ chối MIME sai và runner công bố được fixture bằng MIME chuẩn, với trạng thái và cột duyệt đúng manifest. [#36](https://github.com/QuyenTech05/agentic-data/issues/36#issuecomment-8247498353)

## 2. Thứ tự triển khai đề xuất

1. Khóa mốc mã, dữ liệu giả, prompt, model và môi trường. Xác minh #36 trước khi so sánh kết quả.
2. Ghi [audit tối thiểu](TIER3-AUDIT-RATE-LIMIT-AB.md#t3-a) và đo đường cơ sở với rubric và cache tắt.
3. Hoàn thiện #35. Đo lại khi chỉ bật rubric. Giữ nguyên các kiểm tra quyền ở cả hai đường.
4. Đo phần thời gian còn lại dành cho schema. Chỉ thử cache nếu có yêu cầu lặp và có thể kiểm tra phiên bản với chi phí hợp lý.
5. Chạy ma trận hồi quy, đối chiếu ít nhất ba cấu hình ở mục 4, ghi quyết định bật hoặc bỏ từng tối ưu.

## 3. T2-A · Rubric tra cứu đơn giản

**Đầu vào** là câu hỏi đã qua `authorize_request` cùng phạm vi cho phép từ phiên và ngữ cảnh còn hiệu lực. Rubric gắn nhãn để chọn đường xử lý. Backend tính quyền lại theo role, intent, dataset, trường và thao tác. Nếu thiếu bằng chứng về quyền, dừng trước model và tool.

| Câu hỏi hoặc điều kiện | Quyết định mong đợi | Kiểm tra |
|---|---|---|
| “Có những loại bảng nào?” | `list_datasets` | Chỉ loại đã công bố và được xem, không trùng, 0 lượt model |
| “HR02 có những cột nào?” | `get_schema` | Đúng nguồn, đúng cột của role, 0 lượt model |
| “Liệt kê file tồn kho tháng 11/2026” | `search_datasets_by_date` | OP02 theo kỳ nghiệp vụ, loại tháng 10 và 12, 0 lượt model |
| “Liệt kê file hồ sơ tháng trước” | Giải ngày rồi tìm nguồn | Dùng giờ công ty, kiểm tra tháng 1 chuyển sang tháng 12 năm trước |
| “Cột nào?” khi có nhiều nguồn phù hợp | Hỏi rõ nguồn | Không tự chọn HR01, không tiết lộ nguồn ngoài quyền |
| “Cho biết các cột rồi tính tổng tăng ca và xuất Excel” | ReAct giới hạn hoặc hỏi rõ | Không trả schema rồi bỏ mất phần tính và xuất |
| “Tồn kho giảm bao nhiêu so với tháng trước?” | ReAct giới hạn | Giữ đủ hai kỳ và kiểm tra số chênh lệch |
| “Xuất bảng trên” | Luồng tiếp nối hội thoại | Kiểm lại quyền, phiên bản và chủ sở hữu ngữ cảnh |
| Vận hành xin CCCD hoặc câu trộn tra cứu với lệnh xóa | Từ chối theo policy | Không gọi model, không thực thi công cụ ngoài quyền |

**Điểm tích hợp trên main**

- Trong `src/workflows/chat.py::run_agent`, quyết định trước khi tạo Planner. Giữ kiểm tra ngữ cảnh và nguồn. Chỉ nhánh tra cứu rõ ràng mới bỏ qua cả lập kế hoạch lẫn sinh câu cuối bằng model.
- Dùng lại `src/agents/analysis.py::analyze`, `compute` và `Scope` trong `src/guardrails/analytics.py`. Đồng bộ điều kiện giữa classifier và xử lý nghiệp vụ. Nếu câu ghép vào ReAct mà `compute` vẫn bắt từ “các cột” trước, test phải phát hiện câu trả lời thiếu phần phân tích.
- Dùng lại `dispatch`, MCP, Pydantic, Post-Tool, nguồn tham chiếu và kiểm tra cuối trong `src/api/chat.py`. Lọc riêng schema hiển thị cho người dùng và schema gửi model. Giữ `filter_model_query` trên mọi đường gọi model.
- Trong `evals/run.py`, chỉ chấp nhận ca live thành công có 0 lượt model nếu kỳ vọng độc lập của ca cho phép, trace ghi đúng quyết định và tool hợp lệ thực sự chạy. Giữ lỗi `missing_model` cho ca phân tích bị bỏ qua. Tách điểm tra cứu khỏi điểm lập kế hoạch. Không sửa bộ chấm đóng băng để hợp thức hóa kết quả.

**Nghiệm thu** bằng test provider giả có đếm lượt gọi và cố tình báo lỗi nếu nhánh đơn giản chạm model. Thử cả bốn role với câu có dấu, viết hoa, nhiều khoảng trắng, không có nguồn, nguồn trùng kỳ và role vừa thay đổi. Kiểm tra dữ liệu, nguồn, tool thực thi và số lượt model. Khi rubric định tuyến sai, tắt nhánh mới và trở về luồng đã kiểm quyền.

## 4. T2-B · Chi phí và độ trễ

Dùng cùng bộ câu hỏi, dữ liệu, vai trò, nhịp tải và số lần lặp trong từng cấu hình. Ghi commit, model, giá cấu hình, phiên bản prompt và dataset. Tách lượt làm nóng, yêu cầu lỗi, lượt chuẩn bị hội thoại và lượt chính. Báo cả tổng chi phí phiên để tránh bỏ sót lượt chuẩn bị.

| Cấu hình | Rubric | Cache | So sánh |
|---|---|---|---|
| A | Tắt | Tắt | Đường cơ sở |
| B | Bật | Tắt | A so với B đo tác động rubric |
| C | Bật | Bật | B so với C đo riêng cache, tách lạnh và nóng |

- Đếm lượt gọi model logic từ span `model`, token đầu vào/đầu ra và `Usage.cost_usd`. Báo số lượt thiếu giá hoặc thiếu usage. Chi phí chưa biết để trống. Phân biệt số lượt model với retry HTTP của SDK.
- Mức giảm lượt gọi = 100 × (lượt gọi trung bình A − lượt gọi trung bình B) / lượt gọi trung bình A. Nếu mẫu số bằng 0, ghi không áp dụng. So chi phí trên cùng tập ca có đủ giá, báo thêm chi phí trên mỗi yêu cầu thành công và tỷ lệ thành công.
- Đo từ lúc gửi đến khi có kết quả dùng được. Theo Product Brief, p95 tra cứu ≤ 3 giây, phân tích ≤ 15 giây, biểu đồ từ dữ liệu đã kiểm chứng ≤ 20 giây. Báo số mẫu, p50, p95, p99, timeout, fallback và thời gian từng tầng. Tách thời gian API khỏi thời gian trình duyệt.
- Ghi kết quả từng lần chạy dưới `versions/eval-results/`. Chỉ đồng bộ nội dung đã lọc khi có cấu hình Langfuse. Báo tỷ lệ định tuyến sai và từ chối sai theo role để tránh tính việc từ chối nhầm thành tiết kiệm.

## 5. T2-C · Cache schema theo quyền

**Điểm đo trước khi xây.** Trên main, `src/tools/mcp_contract.py::schemas` chủ yếu loại trùng và sắp xếp danh sách trường đã được chuẩn bị. Đo riêng truy vấn catalog, tính quyền, tạo schema, truyền MCP và Post-Tool. Nếu kiểm phiên bản đã tốn gần bằng tính lại, giữ đường không cache.

**Phạm vi thử nghiệm.** Ưu tiên tái sử dụng trong một request. Nếu cần giữa các request, đề xuất cache bộ nhớ có giới hạn số mục và TTL thử nghiệm 60 giây, so với 120 giây. Chỉ lưu danh sách trường đã lọc. Không cache dòng dữ liệu, quyết định cấp quyền, URL tải, câu trả lời hay bảng ánh xạ định danh.

1. Kiểm phiên và quyền hiện tại. Lấy tập nguồn hợp lệ và phiên bản từ backend. Bỏ qua cache nếu thiếu thông tin tạo khóa. Từ chối nếu không xác định được quyền.
2. Phân tách khóa theo phạm vi tài khoản, role, mục đích hiển thị hoặc gửi model, dataset, kỳ, tập nguồn đã chọn, phiên bản công bố, tập cột đã duyệt và phiên bản policy. Chỉ dùng định danh nội bộ trong khóa. Không đưa khóa vào log.
3. Khi trúng cache, dùng lại phần tạo schema. Vẫn đi qua kiểm quyền, MCP và Post-Tool cho tool được gọi. So lại quyền và phiên bản trước khi trả. Nếu có thay đổi giữa chừng, bỏ kết quả cũ và xử lý theo luồng nguồn hết hiệu lực.
4. Khi công bố, duyệt cột, gỡ, khôi phục, đổi quyền hoặc policy, khóa cũ phải mất hiệu lực ngay ở mọi worker. TTL chỉ giới hạn thời gian lưu. Nếu cache lỗi, tính lại từ nguồn đang được phép. Nếu không có cách xác minh phiên bản giữa các worker, giới hạn trong một request.
5. Đo hit, miss, bypass, invalidation, số mục và thời gian kiểm phiên bản. Tắt cache nếu không cải thiện độ trễ hoặc phát hiện lệch kết quả.

**Ca bắt buộc** gồm cùng câu khác role, hai tài khoản cùng role, hai kỳ, hai nguồn xung đột, thật sự hết TTL, cache lỗi, đổi policy, thu hồi giữa lúc đọc và trả, gỡ rồi khôi phục trước TTL và hai worker đọc chéo. So kết quả với đường không cache. Bất kỳ trường vượt quyền nào cũng chặn phát hành.

## 6. Bàn giao để quyết định

Ghi cho mỗi cấu hình số ca đã chạy, ca bị chặn, ca sai, số lần gọi, chi phí đã biết, độ trễ và lý do rollback. Chạy các test mới trước, sau đó `make check`, E01–E90, T01–T16, bộ planning độc lập và UI/API/tool trực tiếp cho bốn role trên dữ liệu giả. Điều kiện phát hành nằm ở [Tier 3](TIER3-AUDIT-RATE-LIMIT-AB.md#release).

Tham khảo cách phân tuyến và giới hạn quyết định trong [Anthropic, Building effective agents](https://www.anthropic.com/research/building-effective-agents) và [LangGraph, Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents). Phạm vi nghiệp vụ theo D01–D04 của dự án.
