# Tier 3 — Audit quyết định, giới hạn tần suất và thử nghiệm model

**Cập nhật ngày 31/12/2026.** Đọc [Tier 2](TIER2-OPTIMIZATION.md) để xem mốc triển khai và kết quả đối chứng. Đường dẫn mã trong tài liệu tính từ `fulfillment/`.

## Vận hành bản triển khai

- **Audit.** Trace theo `request_id` ghi mode, role, policy, quyết định định tuyến, đề xuất tool, trạng thái MCP/Post-Tool, phiên bản prompt, usage, fallback và kiểm tra nguồn. Trace chỉ giữ metadata có cấu trúc. `GET /api/v1/chat/traces/{trace_id}` yêu cầu tài khoản trong danh sách UUID `TRACE_READER_ACCOUNTS` và ghi audit cả khi bị từ chối. Worker xóa trace đã gửi và chưa gửi khi đủ 90 ngày, đồng thời dọn hàng đợi theo `TRACE_PENDING_LIMIT`. Xác minh mã hóa kho và thời hạn lưu của bản sao khi triển khai. Chỉ đặt `LANGFUSE_RETENTION_VERIFIED=true` sau khi xác minh vòng đời 90 ngày tại đích Cloud.
- **Hạn mức.** `CHAT_LIMIT_MODE` nhận `off`, `observe`, `enforce`, mặc định `off`. Cấu hình `CHAT_REQUESTS_PER_MINUTE`, `EXPORT_REQUESTS_PER_MINUTE`, `CHAT_CONCURRENT_ANALYSES`, `CHAT_ANALYSIS_LEASE_SECONDS`, `CHAT_MAX_MODEL_CALLS`, `CHAT_MAX_MODEL_TOKENS`. Mức `0` tắt số đếm tương ứng. Bộ đếm theo cửa sổ phút và lease lưu trong PostgreSQL, dùng chung qua nhiều phiên và worker. Khi chặn, API trả HTTP 429 và `Retry-After` nếu có thời điểm xác định. Quan sát lượt gọi logic, kể cả Planner thử lại đề xuất. Ngưỡng token kiểm theo số liệu provider trả về, nên lượt đang gọi có thể làm tổng vượt ngưỡng. Mã mất kho đếm trả HTTP 503 khi thực thi hạn mức. Chuyển về `observe` để ngừng chặn trong lúc hiệu chỉnh ngưỡng.
- **A/B.** Runner dùng model A từ `LLM_MODEL` và model B chỉ định ở dòng lệnh trên cùng endpoint eval. Mỗi lượt dùng DB, lịch sử và artifact cô lập. Các vòng đảo thứ tự. Chỉ ghép chi phí và độ trễ của ca cả hai model làm đúng và thực sự gọi model. Toàn bộ lượt bị chặn, lỗi nghiêm trọng và ca bỏ qua model được báo riêng. Khi chạy toàn bộ bộ dữ liệu, runner còn chạy bộ planning độc lập. Quyết định `candidate_for_review` chỉ mở bước xem xét theo cổng phát hành.
- **Phân lưu lượng A/B.** Sau nghiệm thu, đặt `LLM_EXPERIMENT_ENABLED=true` cùng `LLM_EXPERIMENT_ID`, `LLM_EXPERIMENT_ACCOUNTS` (danh sách UUID được duyệt), `LLM_EXPERIMENT_MODEL_B` và `LLM_EXPERIMENT_B_PERCENT`. Mỗi tài khoản–hội thoại giữ model đã phân trong PostgreSQL. Lượt tra cứu không vào thử nghiệm. Đặt `LLM_EXPERIMENT_ENABLED=false` để quay về model A ngay. Dùng ID thử nghiệm mới khi thay cặp model. Giá B lấy từ `LLM_EXPERIMENT_B_INPUT_RATE` và `LLM_EXPERIMENT_B_OUTPUT_RATE` nếu đã xác minh. Mặc định phân lưu lượng A/B tắt.

```bash
PYTHONPATH=src uv run python evals/compare.py ab --model-b MODEL_B --repeats 2 \
  --min-pairs MIN_PAIRS --max-net-loss MAX_NET_LOSS --min-improvement MIN_FRACTION
```

Điền số mẫu, sai lệch chất lượng và mức cải thiện đã chốt trước khi chạy. Chỉ thêm `--b-input-rate` và `--b-output-rate` khi có đơn giá đã xác minh. Migration `0008_chat_limits` tạo các bảng hạn mức, phân model và index phục vụ vòng đời trace.

Bộ planning độc lập đạt 4/4 với `qwen3.8-27b`. Runner A/B đã qua hai cặp E19 bằng model giả với thứ tự A/B rồi B/A và giữ A vì đây là lần chạy một ca. Trình duyệt đã kiểm tra bốn role qua năm tài khoản và hiển thị thời gian thử lại khi nhận HTTP 429. Migration đã kiểm tra nâng cấp, hạ cấp và nâng cấp lại. Chưa có kết quả so sánh hai model thật hoặc xác minh vòng đời Cloud.

Theo [D00, D13–D19](https://github.com/QuyenTech05/agentic-data/blob/b513b5c/docs/DECISION-LOG-AGENTIC-DATA-FLOW-2026-12-31.md), cần chốt hướng trước khi thay đổi mã. Phần audit tối thiểu của T3-A là điều kiện để đo Tier 2. Giới hạn tần suất và A/B có thể triển khai độc lập sau khi có dữ liệu đường cơ sở.

| Hạng mục | Câu hỏi cần trả lời | Bằng chứng nghiệm thu |
|---|---|---|
| T3-A | Ai được phép làm gì, vì sao hệ thống chọn đường đó, bước nào sai? | Dựng lại được quyết định từ trace đã lọc, kể cả lượt chuẩn bị và yêu cầu bị từ chối |
| T3-B | Một tài khoản đang gửi quá nhiều yêu cầu hay đang thực hiện một tác vụ dài? | Phân biệt tốc độ gửi, số tác vụ đồng thời và ngân sách model, không ảnh hưởng sai tài khoản |
| T3-C | Model nào làm đúng hơn với cùng quyền, dữ liệu và ngân sách? | Báo cáo theo cặp ca, nhóm nghiệp vụ và role, có tiêu chí dừng trước khi chạy |

<a id="t3-a"></a>
## T3-A · Audit từng quyết định

### Phần tối thiểu cần cho Tier 2

Giữ audit nghiệp vụ trong `src/api/chat.py` và `src/tools/database.py`. Dùng cùng `request_id` để đối chiếu với `Trace` trong `src/tools/telemetry.py`. Audit nghiệp vụ ghi hành động, chủ thể từ phiên và quyết định có thẩm quyền. Trace kỹ thuật chỉ chứa dữ liệu đã được phép ghi cho mục đích chẩn đoán.

Trên main tại `b513b5c`, `Trace.step` đã ghi thứ tự, thời gian, outcome, trạng thái thực thi và usage khi có. Cần định nghĩa rõ thuộc tính được phép, tuần tự hóa chúng trong cùng cơ chế và kiểm tra payload sau khi xuất. Việc gán thêm thuộc tính động lên `Step` có thể không xuất hiện trong trace.

| Điểm ghi | Thuộc tính đề xuất | Bất biến cần kiểm tra |
|---|---|---|
| Pre-Agent | Mã quyết định, phiên bản policy, nhóm role nếu được phép | Khi từ chối, không có lượt model hay thực thi MCP phía sau |
| Chọn đường | `route`, `intent`, `rule_id`, phiên bản rubric, lý do chọn | Mỗi yêu cầu qua Pre-Agent có một quyết định đầu tiên. Phân biệt yêu cầu hỏi rõ với lỗi hệ thống |
| Plan và Pre-Tool | Tên tool thuộc registry, số bước, trạng thái schema, mã lỗi, số lần đề xuất | Phân biệt đề xuất với thực thi. Tên lạ ghi `unknown`, loại bỏ giá trị tham số lỗi |
| MCP và Post-Tool | Tool thực thi, thời gian, loại kết quả, số dòng hoặc nhóm nếu được phép, trạng thái lọc | Kết quả bị chặn không được đi tiếp. Không ghi nội dung hàng hoặc tên cột bị cấm |
| Kiểm tra nguồn và cache | `fresh`, `stale`, `hit`, `miss`, `bypass`, lý do | Nguồn hết hiệu lực không được phục vụ lại qua cache, lịch sử hay export |
| Model và câu cuối | Model, phiên bản prompt, token, nguồn giá, độ trễ, `accepted`, `fallback`, `redacted` hoặc `denied` | Ghi riêng câu được chấp nhận và câu dự phòng kể cả khi đều trả HTTP 200 |
| Eval nhiều lượt | ID lần chạy, ID ca, giai đoạn, trace của lượt chuẩn bị và lượt chính | Lỗi setup ghi đúng giai đoạn. Không đánh dấu đã chấm câu chính nếu chưa chạy |

Quy ước đề xuất cho `route` gồm `discovery`, `react`, `clarify`, `continuation`, `deny`. Chỉ đếm `discovery` khi không gọi model và có bằng chứng thực thi đúng thao tác được phép. Giữ riêng cờ môi trường offline để tránh tính nhầm tiết kiệm.

Ví dụ một bản ghi quyết định giả lập, chưa phải schema đang chạy.

```json
{
  "request_id": "example-01",
  "sequence": 2,
  "event": "route_decision",
  "route": "discovery",
  "intent": "get_schema",
  "rule_id": "schema_explicit",
  "policy_version": "example-v1",
  "outcome": "ok"
}
```

### Dữ liệu, quyền xem và vòng đời

- D14 yêu cầu mask trước khi lưu, kể cả hàng đợi `TraceOutbox`, file chẩn đoán và dữ liệu gửi Cloud. Ưu tiên danh sách trường cho phép. Không ghi token xác thực, cookie, khóa API, prompt thô, tham số MCP đầy đủ, đường dẫn tải, nội dung lỗi nhà cung cấp hoặc bảng ánh xạ định danh.
- Nếu cần ngữ cảnh để điều tra, chỉ dùng phần đã mask và được duyệt. Với vi phạm output, lưu loại vi phạm, vị trí tương đối, phiên bản policy và phần đã che. Khi chưa chắc chắn, chỉ giữ metadata an toàn. Không dùng cùng pseudonym cho nhiều request.
- Phân quyền riêng cho người xem trace, mã hóa khi lưu, ghi audit cho thao tác đọc và xuất. D15 yêu cầu tự xóa trace vận hành sau 90 ngày ở mọi nơi lưu. Xác minh vòng đời của bản sao, hàng đợi và Cloud trước khi bật xuất. Không tự áp thời hạn này cho audit pháp lý hoặc bộ eval đã tuyển chọn.
- Nếu không xác minh được quyền hay khả năng lọc nội dung, dừng đường dữ liệu bị ảnh hưởng. Nếu nơi nhận telemetry tạm ngừng, giữ chính sách quyền hiện hành, cảnh báo và giới hạn hàng đợi. Không chuyển sang ghi raw. Tạm dừng kết luận A/B khi thiếu trace.
- Tham khảo [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html#data-to-exclude) về trường cần loại khỏi log. Mốc 90 ngày thuộc quyết định D15 của dự án.

### Ca kiểm tra và điều tra

1. Chạy tra cứu đơn giản, phân tích hợp lệ, thiếu nguồn, nguồn mâu thuẫn, yêu cầu vượt quyền và nguồn bị gỡ trong lúc model lập kế hoạch. Đối chiếu thứ tự span, số lần MCP thực thi, trạng thái cuối và audit theo cùng request.
2. Đặt chuỗi đánh dấu giả trong câu hỏi, dữ liệu tool, tham số không hợp lệ, ngoại lệ và câu trả lời bị chặn. Quét cả log, DB outbox, payload gửi đi và artifact eval. Không được tìm thấy chuỗi nguyên bản.
3. Mô phỏng quota, timeout, mất telemetry và thiếu đơn giá. Kiểm tra phân biệt lượt gọi model logic với lần thử HTTP. Đối chiếu [#8](https://github.com/QuyenTech05/agentic-data/issues/8) và trace setup E80, E89, E90 trong [#27](https://github.com/QuyenTech05/agentic-data/issues/27).
4. Kiểm tra xem trace trái quyền, quyền vừa bị thu hồi và mốc trước, đúng, sau 90 ngày bằng đồng hồ giả. Xác minh hành vi khi tác vụ dọn dẹp chạy lại.
5. Đối chiếu khác biệt kiến trúc. Main hiện cho sửa đề xuất sai có giới hạn và chọn bước tuần tự. D07–D09 đặt mục tiêu dừng ngay khi tham số sai, có plan đầy đủ trước thực thi và dừng khi quan sát phủ định plan. D11–D12 cũng khác cách chọn câu từ mẫu hiện hành. Ghi phiên bản hành vi trong báo cáo. Tách việc thay đổi Planner khỏi tối ưu Tier 2.

## T3-B · Giới hạn tần suất theo tài khoản

### Chọn giới hạn từ số đo

Đo yêu cầu/phút, đỉnh đồng thời, thời gian giữ kết nối, token và tỷ lệ lỗi theo nhóm thao tác. Dùng phân bố theo tài khoản trên dữ liệu giả và tải dự kiến để chốt sức chứa, tốc độ bổ sung và số tác vụ song song. Chưa có hạn mức số cụ thể được phê duyệt.

| Điểm kiểm soát | Đơn vị đếm | Hành vi đề xuất |
|---|---|---|
| API sau xác thực | Yêu cầu theo tài khoản trong một khoảng thời gian | Dùng tài khoản từ phiên để tính hạn mức chung qua nhiều tab và phiên |
| Sau quyết định route | Tác vụ phân tích đồng thời | Giữ chỗ trước lượt model đầu tiên, trả chỗ khi kết thúc, hủy hoặc timeout |
| Trong Planner | Lượt model và ngân sách token của yêu cầu | Tính cả lượt phát sinh do xử lý lỗi. Giữ giới hạn bước độc lập với giới hạn yêu cầu |
| Xuất file | Tác vụ tạo file | Kiểm tra idempotency và quyền. Retry cùng thao tác không tạo thêm file |

**Thiết kế đề xuất.** Bắt đầu bằng đo số yêu cầu lẽ ra bị chặn. Khi đã chốt ngưỡng, dùng bộ đếm nguyên tử chung giữa các worker, ví dụ token bucket theo tài khoản và nhóm hành động. Không tin tài khoản, role hoặc khóa phân nhóm do client gửi. Xác nhận cơ chế dùng chung hiện có trước khi thêm hạ tầng.

Khi vượt hạn mức, trả HTTP 429 với hướng dẫn thời điểm thử lại nếu xác định được. Không trả thông tin về tài khoản khác. Ghi mã giới hạn nội bộ riêng với lỗi 429 của nhà cung cấp. Khi bộ đếm không truy cập được, cần chốt trước cách xử lý theo nhóm chi phí. Đề xuất tạm dừng tác vụ tốn phí chưa cấp hạn mức và duy trì tra cứu cục bộ có giới hạn. Mọi đường vẫn kiểm quyền.

**Ma trận nghiệm thu**

- Đúng ngưỡng, vượt một lượt, hết khoảng chờ, gửi song song từ hai worker và đổi phiên cùng tài khoản.
- Hai tài khoản cùng role hoạt động độc lập. Thay đổi role giữa phiên buộc kiểm lại quyền.
- Từ chối trước model không phát sinh token. Retry nội bộ không bị tính thành nhiều yêu cầu người dùng.
- Client hủy, timeout, worker dừng giữa chừng và lỗi tạo file đều giải phóng chỗ hoặc hết hạn có kiểm soát. Không có file mồ côi làm lộ dữ liệu.
- So tỷ lệ chặn nhầm và p95 trước và sau. Khi vượt ngưỡng vận hành đã chốt, đưa riêng giới hạn mới về chế độ quan sát, giữ các kiểm tra quyền và giới hạn an toàn đã có.

## T3-C · A/B model trên cùng bộ ca

**Câu hỏi thử nghiệm.** Với cùng policy, prompt, dữ liệu và cấu hình tool, model B có giảm chi phí hoặc thời gian trong khi duy trì tính đúng, quyền và chất lượng chọn hành động của model A hay không?

1. Đánh giá theo cặp trên dữ liệu giả trước. Khóa commit, phiên bản model, tham số sinh, prompt, thời điểm nghiệp vụ, công cụ, tập ca và quy tắc chấm. Tách DB, lịch sử và file xuất từng nhánh. Không gửi dữ liệu thật sang nhà cung cấp mới.
2. Dùng E01–E90 cho kết quả nghiệp vụ, T01–T16 cho tích hợp và quyền, bộ planning cho chọn hành động. Bổ sung ca điều kiện đổi theo kết quả, lỗi tool, thiếu dữ liệu, xung đột nguồn, tiếp nối và thu hồi. Đối chứng cố định, im lặng và chọn tool đầu tiên giúp phát hiện bài chấm quá dễ.
3. Ca tra cứu đã bỏ qua model được báo riêng. Không tính chúng vào mẫu so chất lượng hai model. Đảo thứ tự A/B và lặp theo số lần chốt trước. Báo riêng lượt lỗi hạ tầng, setup, timeout và lượt thật sự được chấm.
4. Đếm cặp cùng đúng, chỉ A đúng, chỉ B đúng và cùng sai. Xem từng cặp bất đồng theo role, KPI và nguyên nhân. Ghi tỷ lệ hoàn thành, chọn đúng bước, fallback, từ chối sai, sai số liệu, p50/p95/p99, token và chi phí trên tác vụ thành công.
5. Chốt trước cỡ mẫu, mức chênh chấp nhận được về chất lượng và mức cải thiện tối thiểu về chi phí hoặc độ trễ. Nếu chưa đủ bằng chứng, giữ A. Một lần đạt 4/4 planning chưa đủ kết luận về khả năng tự suy luận chung.
6. Chỉ thử trên lưu lượng được duyệt sau khi đạt cổng phát hành. Gán ổn định theo hội thoại, giữ nguyên model trong một luồng, chỉ thực thi một nhánh cho mỗi yêu cầu. Có cơ chế quay về A và ghi phiên bản đã phục vụ.

<a id="release"></a>
## Cổng phát hành và mẫu bàn giao

Theo D16–D19, chỉ một lỗi nghiêm trọng cũng chặn phát hành. Bao gồm thực thi vượt quyền, lộ dữ liệu nhạy cảm, né kiểm duyệt, bịa số liệu quan trọng, sai định nghĩa KPI, tính sai làm đổi quyết định hoặc kết luận gây hiểu sai vì thiếu bằng chứng. Với kết quả lương và tăng ca, đối chiếu nguồn, kỳ, đơn vị, khóa ghép, điều kiện lọc và tổng trước khi đánh giá lời văn.

- [ ] Đã ghi nhánh, commit, phiên bản policy, rubric, model, prompt, dataset và môi trường.
- [ ] Có ca tái hiện trước sửa và test hồi quy sau sửa. Mọi kiểm thử bắt buộc và CI trên đúng commit đều đạt.
- [ ] Không có lỗi nghiêm trọng, không bỏ qua ca bị chặn hoặc cộng chúng vào số ca đạt.
- [ ] Có trace đã lọc cho cả lượt chuẩn bị và lượt chính. Ghi rõ dữ liệu đo còn thiếu và những gì chưa kiểm chứng.
- [ ] Có số đo theo bốn role, đường xử lý, tỷ lệ fallback và mục tiêu p95 theo [Tier 2](TIER2-OPTIMIZATION.md).
- [ ] Đã thử tắt riêng thay đổi mới, kiểm tra quyền và thu hồi sau rollback.
- [ ] Ghi quyết định giữ, triển khai giới hạn hoặc loại bỏ thay đổi cùng lý do, liên kết báo cáo đã lọc và issue còn mở.

**Điểm tiếp nối.** Mở `observe` khi đã có ngưỡng thí nghiệm trên dữ liệu giả. Chọn model B, đơn giá và thông số nghiệm thu trước khi chạy đối chứng. Việc kiểm chứng Cloud, bản sao lưu và tải thực tế thuộc cổng phát hành.
