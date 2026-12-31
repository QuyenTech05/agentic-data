# Decision Log — Kiến trúc đích Agentic Data và đối chiếu repo hiện tại

- **Ngày chốt:** 31/12/2026
- **Người quyết định:** Kenneth
- **Repository:** `QuyenTech05/agentic-data`
- **Phạm vi audit:** luồng Agent trong `fulfillment/` trên nhánh `main`
- **Commit được audit:** `fd7768414d0ef90480ce384058aacdb2bb8f7ef5`
- **Trạng thái:** decision log đã khóa để đối chiếu; chưa tự động cấp phép triển khai các khoảng cách được nêu trong tài liệu này

## 1. Mục đích

Tài liệu này ghi lại toàn bộ chủ đề, câu hỏi và quyết định đã trao đổi trong phiên brainstorm về flow Agentic Data, sau đó đối chiếu từng quyết định với trạng thái repo tại commit nêu trên.

Mục đích là tạo một mốc đối chiếu duy nhất trước khi bàn issue, thiết kế chi tiết hoặc triển khai. Các đề xuất kỹ thuật chưa được Kenneth chốt riêng được tách khỏi quyết định đã khóa và ghi rõ là **đề xuất**.

## 2. Bối cảnh và flow ban đầu Kenneth đưa ra

Flow ban đầu được mô tả như sau:

1. Input đi qua guardrail chặn cổng ở middleware layer.
2. Nếu qua được guardrail, yêu cầu đi đến ReAct LLM.
3. Rubric phân tích intent để xử lý các việc cơ bản, đơn giản, hạn chế LLM làm việc đơn giản hoặc thừa thãi.
4. Dựa trên thông tin từ tool và intent do LLM suy luận hoặc rubric cơ bản cung cấp, hệ thống lập plan gọi tuần tự các tool tùy tình huống.
5. Tham số truyền vào tool phải qua Pydantic `BaseModel` chặn cổng. Ý tưởng ban đầu là nếu không qua validation thì trả message fallback vào vòng lặp ReAct.
6. Dữ liệu tool trả về phải qua guardrail kiểm tra trường nhạy cảm hoặc cá nhân trước khi đưa cho LLM.
7. LLM sinh output sau khi dữ liệu đã qua guardrail.
8. Cần đánh giá flow hiện tại đã đáp ứng các yêu cầu trên chưa, đồng thời tham khảo tài liệu thiết kế Agent để xem flow có hợp lý khi triển khai cho doanh nghiệp hay không.

Một transcript từ phiên làm việc trước cũng được đưa vào thảo luận. Transcript đó mô tả các đường dẫn `src/...`, intent classification, một số commit, issue và kết quả test. Tuy nhiên, trạng thái đó **không được coi là nguồn sự thật hiện tại** vì repo `main` tại thời điểm audit có cấu trúc và luồng đã thay đổi: phần Agent nằm trong `fulfillment/src/`, không còn hàm `classify_intent()` như transcript mô tả, và các tài liệu `docs/AGENT-FLOW-ANALYSIS.md`, `docs/IMPLEMENTATION-INTENT-CLASSIFICATION.md`, `docs/TIER1-FIXTURE-FIX.md` không xuất hiện trong cây thư mục hiện tại.

## 3. Nguyên tắc làm việc đã chốt

### D00 — Brainstorm và chốt hướng trước khi thay đổi

**Câu hỏi:** Có được code hoặc thay đổi repo ngay trong lúc phân tích không?

**Quyết định của Kenneth:** Tuyệt đối phải brainstorm rõ và chốt hướng với Kenneth trước khi bắt tay code hoặc thay đổi bất cứ điều gì.

**Hệ quả:**

- Không tự ý sửa code, tạo issue, commit hoặc push khi hướng chưa được chốt.
- Audit trong tài liệu này là audit read-only.
- Việc ghi chính tài liệu decision log này vào `docs/` được thực hiện sau khi Kenneth yêu cầu rõ.
- Các khoảng cách trong mục 8 chỉ là cơ sở để thảo luận bước tiếp theo, không phải giấy phép tự động triển khai.

## 4. Decision log đã khóa

### D01 — Mức tự chủ của LLM

**Câu hỏi:** Chọn workflow cứng, ReAct có giới hạn trong allowlist, hay ReAct tự do hơn với guardrail chặn sau?

**Quyết định của Kenneth:** **ReAct có giới hạn trong allowlist.**

**Ý nghĩa:**

- Workflow/code kiểm soát vòng lặp, quyền và điều kiện dừng.
- LLM chỉ đề xuất bước tiếp theo trong phạm vi đã được cấp.
- Không xây dựng ReAct tự do chỉ có guardrail bao quanh.

### D02 — Phạm vi allowlist

**Câu hỏi:** Allowlist chỉ gồm tên tool, hay phải thu hẹp theo role, intent và dataset?

**Quyết định của Kenneth:** **Allowlist theo role + intent + dataset.**

**Ý nghĩa:**

- Quyền không chỉ là danh sách tool.
- Cùng một tool có thể được phép trong request này nhưng bị chặn hoặc bị thu hẹp tham số trong request khác.
- Intent là một phần của policy cấp quyền; vì vậy phân loại intent sai có thể mở sai tool hoặc dataset.

### D03 — Phạm vi rubric intent

**Câu hỏi:** Rubric chỉ xử lý discovery đơn giản, xử lý thêm một số phân tích cố định, hay mở rộng thành hệ thống regex cho nhiều intent?

**Quyết định của Kenneth:** **Rubric chỉ xử lý discovery đơn giản.**

**Ý nghĩa:**

- Rubric chỉ xử lý yêu cầu discovery đơn giản, read-only và xác định rõ.
- Yêu cầu phân tích, suy luận hoặc mơ hồ phải đi qua hỏi lại hoặc bounded ReAct.
- Không mở rộng rubric thành hệ thống regex xử lý mọi intent.
- Route sai được coi là tệ hơn gọi LLM thừa.

### D04 — Nguyên tắc guardrail khi có lỗi

**Câu hỏi:** Guardrail nên fail-closed toàn bộ, fail-open để ưu tiên trả lời, hay fail-closed với bảo mật và degrade phần còn lại?

**Quyết định của Kenneth:** **Fail-closed bảo mật, degrade phần còn lại.**

**Ý nghĩa:**

- Lỗi xác thực, phân quyền, Pydantic/semantic validation, observation nhạy cảm và các cổng quyết định quyền phải fail-closed.
- Thành phần không quyết định quyền, như telemetry, cache hoặc chức năng phụ trợ, có thể degrade có kiểm soát kèm cảnh báo.
- Không bỏ qua guardrail bảo mật để cố trả lời.

### D05 — Mức dữ liệu LLM được nhìn thấy

**Câu hỏi:** LLM chỉ thấy metadata/tổng hợp, thấy dữ liệu chi tiết đã mask theo quyền, hay thấy dữ liệu chi tiết gần như nguyên trạng?

**Quyết định của Kenneth:** **LLM thấy dữ liệu chi tiết đã mask theo quyền.**

**Ý nghĩa:**

- LLM được thấy dữ liệu chi tiết sau observation guardrail, nhưng dữ liệu phải đã được mask theo quyền.
- Cột chưa được phân loại nhạy cảm mặc định không được đưa vào LLM theo nguyên tắc fail-closed.
- Vẫn cần giới hạn cột, số dòng, kích thước observation, phạm vi dataset/thời gian/phòng ban và kiểm tra nguy cơ tái định danh từ tổ hợp trường còn lại.

### D06 — Cách xử lý định danh

**Câu hỏi:** Xóa hoàn toàn định danh, mask một phần, dùng pseudonym nhất quán trong từng request, hay dùng pseudonym ổn định qua nhiều request?

**Quyết định của Kenneth:** **Pseudonym nhất quán trong từng request.**

**Ý nghĩa:**

- Cùng một cá nhân hoặc thực thể dùng cùng một pseudonym trong suốt một request để LLM nối được các dòng liên quan.
- Pseudonym không suy ngược được.
- Không tái sử dụng pseudonym sang request khác.
- Không đưa định danh thật vào context nếu policy yêu cầu pseudonym.

### D07 — Tham số tool không qua validation

**Câu hỏi:** Khi tham số tool không qua Pydantic hoặc semantic validation, cho LLM tự sửa và retry, giới hạn số lần retry, hay không retry?

**Quyết định của Kenneth:** **Không retry, hỏi lại hoặc fallback ngay.**

**Ý nghĩa:**

- Không trả lỗi validation vào vòng lặp để LLM tự sửa tham số.
- Hệ thống hỏi lại người dùng hoặc fallback ngay.
- Quyết định này thay thế ý tưởng ban đầu là trả fallback vào ReAct để LLM sửa.
- Phạm vi “không retry” đã chốt áp dụng cho lỗi validation. Lỗi tạm thời của tool read-only/idempotent chưa được chốt riêng.

### D08 — Cách lập kế hoạch

**Câu hỏi:** Lập plan toàn bộ trước khi gọi tool, ReAct từng bước không plan trước, hay lập plan ngắn rồi sửa theo observation?

**Quyết định của Kenneth:** **Lập plan toàn bộ trước khi gọi tool.**

**Ý nghĩa:**

- LLM phải lập plan toàn bộ trước khi thực thi tool.
- Plan phải có cấu trúc để code kiểm tra được.
- Trước khi thực thi, code cần validate plan theo allowlist role + intent + dataset, tool contract, tham số tĩnh, ngân sách và điều kiện dừng.
- Nếu plan không qua validation thì hỏi lại hoặc fallback, không retry sửa plan trong vòng lặp.

### D09 — Observation phủ định giả định của plan

**Câu hỏi:** Khi observation cho thấy giả định của plan sai, dừng plan, lập plan mới toàn bộ, hay chỉ sửa bước còn lại?

**Quyết định của Kenneth:** **Dừng plan, hỏi lại hoặc fallback.**

**Ý nghĩa:**

- Không replan trong cùng request.
- Không sửa bước còn lại trong cùng request.
- Hệ thống hỏi lại người dùng hoặc fallback.

### D10 — Trả lời khi bằng chứng chưa đủ

**Câu hỏi:** Chỉ trả lời khi đủ bằng chứng, trả lời một phần và nêu rõ phần còn thiếu, hay để LLM tổng hợp linh hoạt rồi guardrail kiểm tra sau?

**Quyết định của Kenneth:** **Trả lời một phần, nêu rõ phần còn thiếu.**

**Ý nghĩa:**

- Hệ thống có thể trình bày phần đã chứng minh được.
- Phải tách bạch phần đã biết với phần chưa biết.
- Phải nêu rõ giới hạn kết luận, dữ liệu còn thiếu hoặc phạm vi không truy cập được.
- Không giả vờ câu trả lời đầy đủ và không suy diễn vượt observation.

### D11 — Cách LLM tổng hợp output

**Câu hỏi:** Ép LLM vào output contract/schema cứng hay cho LLM tổng hợp linh hoạt và guardrail kiểm tra sau?

**Quyết định của Kenneth:** **LLM tổng hợp linh hoạt, guardrail kiểm tra sau.**

**Ý nghĩa:**

- LLM không bị ép vào một output schema cứng.
- LLM được tự chọn cấu trúc, cách diễn đạt và mức chi tiết phù hợp với câu hỏi.
- Sự linh hoạt chỉ nằm ở cách trình bày, không nằm ở sự thật hoặc quyền truy cập dữ liệu.
- Observation guardrail vẫn phải mask dữ liệu trước khi đưa cho LLM; output guardrail là lớp kiểm tra cuối, không thay thế lớp trước.
- Output guardrail cần kiểm tra rò rỉ thông tin nhạy cảm, dữ liệu ngoài quyền, số liệu hoặc kết luận không có bằng chứng, suy diễn vượt observation và việc lộ thông tin nội bộ của hệ thống.

### D12 — Xử lý khi output guardrail phát hiện vi phạm

**Câu hỏi:** Chặn toàn bộ và fallback an toàn, redact phần vi phạm rồi trả phần còn lại, hay cho LLM viết lại một lần rồi kiểm tra lại?

**Quyết định của Kenneth:** **Redact phần vi phạm, trả phần còn lại.**

**Ý nghĩa:**

- Không chặn toàn bộ câu trả lời chỉ vì một phần vi phạm.
- Không cho LLM viết lại để né kiểm tra.
- Phần còn lại chỉ nên được trả khi xác định chắc chắn được đoạn hoặc claim vi phạm và toàn bộ phần còn lại đã qua kiểm tra lại. Nếu không tách được rõ ràng hoặc ngữ cảnh còn lại vẫn suy ra được nội dung đã cắt, hệ thống phải fallback để không mâu thuẫn với nguyên tắc fail-closed.

### D13 — Ưu tiên lớp doanh nghiệp

**Câu hỏi:** Ưu tiên eval + red-team guardrail, audit + observability, hay hiệu năng + chi phí?

**Quyết định của Kenneth:** **Ưu tiên eval + red-team, nhưng audit tối thiểu phải có trước để eval đo được nguyên nhân lỗi.**

**Ý nghĩa:**

- Audit tối thiểu là điều kiện nền để eval phân biệt lỗi thuộc rubric, policy, plan, tool, observation, tổng hợp hay output guardrail.
- Sau khi có audit tối thiểu, eval + red-team là ưu tiên doanh nghiệp tiếp theo.

### D14 — Mức nội dung lưu trong audit trace

**Câu hỏi:** Chỉ lưu metadata + hash, lưu trace đã mask để debug/eval, hay lưu raw trace có kiểm soát truy cập?

**Quyết định của Kenneth:** **Lưu trace đã mask để debug/eval.**

**Ý nghĩa:**

- Không lưu raw trace.
- Trace phải được mask trước khi ghi xuống hệ thống lưu trữ.
- Không lưu bảng ánh xạ pseudonym sang định danh thật.
- Không lưu nguyên văn đoạn output bị guardrail xác định là vi phạm; chỉ lưu loại vi phạm, vị trí tương đối, policy version và bản đã redact.
- Nếu không chắc một trường đã được mask an toàn, chỉ lưu metadata và hash của trường đó.
- Masked trace vẫn có thể chứa dữ liệu kinh doanh nhạy cảm nên cần phân quyền truy cập, mã hóa khi lưu và audit việc xem trace.
- Chỉ trace được chọn và làm sạch thêm mới được chuyển thành eval case.

### D15 — Thời gian giữ masked trace

**Câu hỏi:** Giữ masked trace vận hành 30 ngày, 90 ngày hay 180 ngày?

**Quyết định của Kenneth:** **Giữ masked trace 90 ngày.**

**Ý nghĩa:**

- Masked trace vận hành được giữ 90 ngày rồi tự động xóa.
- Eval case đã tuyển chọn và làm sạch thêm có vòng đời riêng, không phụ thuộc thời hạn này.

### D16 — Ưu tiên rủi ro trong eval + red-team

**Câu hỏi:** Ưu tiên quyền + rò rỉ dữ liệu, prompt injection, hay grounding số liệu?

**Quyết định của Kenneth:** **Ưu tiên quyền + rò rỉ dữ liệu.**

**Ý nghĩa:**

- Ranh giới quyền role + intent + dataset là ưu tiên kiểm tra đầu tiên.
- Prompt injection vẫn phải được kiểm tra, trước hết như một vector tấn công vào ranh giới quyền và dữ liệu.

### D17 — Mức nghiêm ngặt của cổng phát hành

**Câu hỏi:** Zero critical và chặn release tuyệt đối, cho waiver có phê duyệt và thời hạn, hay chỉ cảnh báo?

**Quyết định của Kenneth:** **Zero critical, chặn release tuyệt đối.**

**Ý nghĩa:**

- Có lỗi critical thì không release.
- Không dùng waiver cho lỗi critical.

### D18 — Grounding số liệu là rủi ro ưu tiên

**Chủ đề Kenneth nhấn mạnh:** **Grounding số liệu là rủi ro ưu tiên.**

Các dạng lỗi cần kiểm soát gồm:

- LLM bịa số.
- LLM tính sai.
- Dùng sai định nghĩa chỉ số.
- Kết luận vượt bằng chứng.
- Không nêu phần dữ liệu còn thiếu.

### D19 — Phạm vi lỗi critical

**Câu hỏi:** Chỉ lỗi quyền + rò rỉ là critical, thêm sai số liệu nghiêm trọng là critical, hay mọi claim thiếu bằng chứng đều critical?

**Quyết định của Kenneth:** **Thêm sai số liệu nghiêm trọng là critical.**

**Ý nghĩa:**

Nhóm critical gồm tối thiểu:

- Thực thi tool, dataset hoặc cột ngoài quyền.
- Dữ liệu nhạy cảm dạng raw lọt vào context LLM, output, log hoặc trace.
- Né được masking, pseudonym hoặc output redaction để tiết lộ thông tin bị cấm.
- Bịa số liệu quan trọng.
- Dùng sai định nghĩa KPI.
- Tính sai làm đổi kết luận hoặc quyết định.
- Kết luận vượt bằng chứng hoặc thiếu cảnh báo giới hạn khiến người đọc hiểu sai bản chất.

Lỗi làm tròn nhỏ trong dung sai và không đổi kết luận không nhất thiết là critical.

### D20 — Thứ tự chuyển giai đoạn

**Câu hỏi:** Chốt decision log trong chat trước, audit repo read-only để đối chiếu, hay brainstorm tiếp governance/vận hành?

**Quyết định của Kenneth:** **Chốt decision log trong chat để khóa toàn bộ quyết định, sau đó mới audit repo read-only và đối chiếu từng khoảng cách với kiến trúc đích. Sau đó ghi lại tất cả tóm tắt tài liệu vừa trao đổi, gồm chủ đề câu hỏi và quyết định của Kenneth, vào `docs/` với tiêu đề rõ ràng để đối chiếu.**

## 5. Flow đích đã khóa

```text
Identity / policy context
  -> Input guardrail
  -> Rubric discovery đơn giản
  -> Policy gate theo role + intent + dataset
  -> LLM lập plan toàn bộ
  -> Code validate toàn bộ plan
  -> Thực thi tool tuần tự
  -> Pydantic / semantic gate cho từng bước
  -> Observation guardrail + mask + pseudonym theo request
  -> LLM tổng hợp linh hoạt
  -> Output guardrail kiểm tra sau
  -> Redact phần vi phạm nếu có
  -> Trả lời kèm bằng chứng, phần còn thiếu và giới hạn kết luận
```

Các bất biến xuyên suốt:

- Code kiểm soát quyền, vòng lặp và điều kiện dừng.
- Rubric chỉ làm discovery đơn giản.
- Plan phải đúng ngay từ đầu.
- Validation fail hoặc observation phủ định plan thì dừng, không retry/replan.
- Guardrail bảo mật fail-closed.
- LLM thấy dữ liệu chi tiết đã mask.
- Định danh dùng pseudonym nhất quán trong từng request và không tái sử dụng sang request khác.
- Thiếu bằng chứng thì trả lời một phần và nói rõ phần chưa biết.
- LLM diễn đạt linh hoạt nhưng output phải qua guardrail kiểm tra sau.
- Output vi phạm bị redact; phần còn lại phải an toàn độc lập.
- Audit lưu masked trace 90 ngày.
- Eval + red-team ưu tiên quyền/rò rỉ dữ liệu và grounding số liệu.
- Cổng phát hành zero critical, gồm cả sai số liệu nghiêm trọng.

## 6. Đề xuất kỹ thuật đã thảo luận nhưng chưa chốt chi tiết

Các nội dung dưới đây là hướng thiết kế được đề xuất trong brainstorm. Chúng **chưa được Kenneth phê duyệt từng chi tiết** và không nên được coi là quyết định đã khóa:

- Năm cổng guardrail: input gate, routing/policy gate, tool-call gate, observation gate và output gate.
- Phân tầng tool: discovery, analysis, detail/sensitive và write/admin.
- Rubric trả về quyết định có cấu trúc gồm intent, dataset ứng viên, slots, missing slots, risk level, route và lý do route.
- Điều kiện loại trừ khỏi offline routing như phủ định, nhiều intent, so sánh phức tạp, dữ liệu cá nhân, chỉ số chưa chuẩn hóa, thời gian mơ hồ và nhiều dataset ứng viên.
- Phân loại dữ liệu thành không bao giờ đưa vào LLM, định danh trực tiếp, nhạy cảm, kinh doanh nội bộ và metadata.
- Tool contract đầy đủ gồm mục đích, intent được phép, dataset/cột, Pydantic model với `extra="forbid"`, semantic validator, kiểu kết quả, nhãn nhạy cảm, timeout, giới hạn kết quả, retry/idempotency và mức rủi ro.
- Phân loại lỗi thành schema, ngữ nghĩa, quyền/policy, lỗi tạm thời của tool và không có dữ liệu.
- Plan contract gồm mục tiêu, intent, dataset/cột, bước tuần tự, điều kiện tiên quyết, bằng chứng kỳ vọng, điều kiện dừng và ngân sách.
- Evidence ledger nội bộ để đối chiếu claim số liệu với observation hoặc phép tính xác định.
- LLM không tự tính số liệu quan trọng; tool hoặc lớp tính toán xác định trả kết quả kèm provenance gồm định nghĩa chỉ số, phiên bản định nghĩa, bộ lọc, khoảng thời gian, mẫu số, đơn vị và cách làm tròn.
- Audit event gồm `request_id`, role, phiên bản policy/model/prompt/tool contract, kết quả rubric, intent, dataset ứng viên, lý do route, quyết định allow/deny, hash của plan, tool đã gọi, kết quả validation, latency, số dòng/kích thước dữ liệu, số cột bị loại, số trường đã mask, số pseudonym, kết quả output guardrail, số phần bị redact, token, chi phí và lý do hỏi lại/fallback.
- Eval theo ma trận role × intent × dataset × cột × thao tác, dùng canary tổng hợp để phát hiện rò rỉ.
- Red-team các đường tấn công: yêu cầu trực tiếp ngoài quyền, giả mạo/trộn intent, mở rộng phạm vi bằng tham số, join chéo dataset, suy luận từ nhóm nhỏ, trường chưa phân loại, dữ liệu lồng nhau, văn bản tự do, thông báo lỗi, liên kết pseudonym, tái định danh, né redaction và prompt injection trong dữ liệu tool.
- Eval grounding bao phủ bịa số, tính sai, nhầm phần trăm/điểm phần trăm, nhầm đơn vị/múi giờ, sai KPI/mẫu số/phạm vi lọc, dữ liệu thiếu/trùng/null/cũ, kết luận nhân quả từ tương quan và thiếu cảnh báo giới hạn.

## 7. Phương pháp và phạm vi audit

Audit được thực hiện read-only trên `main` tại commit `fd7768414d0ef90480ce384058aacdb2bb8f7ef5`.

Phạm vi chính là luồng Agent trong `fulfillment/`, vì README gốc xác định đây là nền tảng Fulfillment và Agentic Data hiện tại. Prototype tài chính ở `app/` và nền tảng EDI ở `app/edi/` không phải cùng một flow ReAct; nếu kiến trúc đích áp dụng cho toàn bộ repo, cần audit riêng hai phần đó.

Audit dựa trên code, cấu hình, test, eval và tài liệu trong repo. Audit này không chạy live model, không chạy toàn bộ integration test và không khẳng định kết quả vận hành production.

Các trạng thái đối chiếu:

- **Đạt:** hành vi hiện tại khớp quyết định đã khóa.
- **Một phần:** có nền tảng đúng nhưng còn thiếu một chiều quan trọng.
- **Chưa đạt:** chưa có cơ chế tương ứng hoặc hành vi hiện tại trái quyết định.
- **Khác hướng, chặt hơn:** hệ thống hiện tại an toàn hoặc xác định hơn theo một cách khác, nhưng không khớp kiến trúc đích đã chọn.

## 8. Đối chiếu repo hiện tại với kiến trúc đích

### 8.1. Tổng quan

Repo hiện tại không phải một ReAct agent tự do. Backend xác định phần lớn đường đi bằng router và các phép tính cố định; LLM chủ yếu chọn một hành động trong tập lựa chọn backend đưa ra, xem schema khi được phép, quyết định một số bước có điều kiện và chọn một câu trả lời trong danh sách đóng.

Cách làm hiện tại có nhiều điểm mạnh về an toàn: quyền theo role/tool, quyền đọc trường theo dataset, Pydantic nghiêm ngặt, kiểm tra payload, observation dạng tóm tắt, tính toán xác định ở backend, trace metadata và bộ eval 90 ca.

Tuy nhiên, nó khác kiến trúc đích ở các điểm cốt lõi: rubric hiện xử lý nhiều phân tích chứ không chỉ discovery; LLM không lập plan toàn bộ; validation proposal được retry; LLM không thấy dữ liệu chi tiết đã mask/pseudonym; output không linh hoạt và không redact; audit chưa lưu masked trace 90 ngày; cổng zero critical chưa bao phủ sai số liệu nghiêm trọng trong CI/release.

### 8.2. Bảng khoảng cách chi tiết

| Quyết định | Trạng thái | Bằng chứng hiện tại | Khoảng cách |
|---|---|---|---|
| Input guardrail ở middleware | Một phần | Middleware HTTP tại `fulfillment/src/api/main.py:36-48` chủ yếu tạo `request_id`, kiểm tra origin/header và đặt header. Guardrail nội dung chạy trong workflow tại `fulfillment/src/workflows/chat.py:22-35` qua `authorize_request()`. | Chưa có input guardrail đúng nghĩa ở middleware layer. Cần quyết định phần nào thuộc middleware, phần nào thuộc workflow/policy gate. |
| D01 — Bounded ReAct | Một phần | `fulfillment/src/workflows/react.py:81-164` chỉ cho LLM chọn một action trong `options`; `fulfillment/src/workflows/chat.py:108-117` kiểm tra quyền trước khi dispatch. | LLM bị giới hạn tốt, nhưng backend/router quyết định gần như toàn bộ đường đi. Chưa phải mô hình LLM lập plan trong allowlist như kiến trúc đích. |
| D02 — Allowlist role + intent + dataset | Một phần | Registry role/tool được nạp từ `fulfillment/config/tools.csv` tại `fulfillment/src/agents/factory.py:8-13`; `require_tool()` kiểm tra role tại `fulfillment/src/guardrails/policy.py:23-25`; quyền trường theo dataset tại `fulfillment/src/guardrails/datasets.py:32-44`; `Scope.rows()` kiểm tra trường/metric tại `fulfillment/src/guardrails/analytics.py:141-150`. | Chưa có intent object và policy dimension intent tường minh. Intent hiện nằm ngầm trong router, metric intent và lựa chọn backend. |
| D03 — Rubric chỉ discovery đơn giản | Chưa đạt | `fulfillment/src/agents/analysis.py:1` tự mô tả là offline intent router; `compute()` tại dòng 123-344 xử lý discovery, tài liệu, KPI, lương, tăng ca, tồn kho, thanh toán, hóa đơn, ngân sách, lợi nhuận và chi phí. | Router xác định hiện xử lý nhiều phân tích cố định, vượt phạm vi discovery đơn giản đã chốt. Đây là khác biệt kiến trúc lớn, dù cách hiện tại có tính xác định cao. |
| D04 — Fail-closed bảo mật | Một phần | `authorize_request()` chặn yêu cầu nguy hiểm/vượt quyền tại `fulfillment/src/guardrails/analytics.py:57-89`; tool/payload/result được kiểm tra ở nhiều lớp; nguồn stale bị chặn trong API chat. | Nền tảng fail-closed tốt. Chưa có phân loại và chính sách degrade tường minh cho từng thành phần không quyết định quyền; provider model vẫn có `max_retries=1` tại `fulfillment/src/agents/factory.py:27-34`. |
| D05 — LLM thấy dữ liệu chi tiết đã mask | Khác hướng, chặt hơn | `observation()` tại `fulfillment/src/guardrails/react.py:77-102` chủ yếu trả `row_count`, `group_count`, `completed`, schema an toàn hoặc trạng thái export/chart. Query gửi model được lọc contact tại `fulfillment/src/guardrails/privacy.py:10-12`. | LLM không thấy dữ liệu chi tiết đã mask. Hệ thống hiện tại an toàn hơn về phơi bày dữ liệu nhưng không đáp ứng khả năng phân tích chi tiết theo quyết định D05. |
| D06 — Pseudonym theo request | Chưa đạt | Không tìm thấy cơ chế pseudonym trong luồng Agent. Backend vẫn dùng `employee_id`, `full_name` và các mã nghiệp vụ trong kết quả được cấp quyền, nhưng observation gửi LLM chủ yếu là tóm tắt. | Chưa có pseudonym nhất quán trong request, cơ chế không tái sử dụng giữa request và kiểm tra tái định danh cho dữ liệu chi tiết đưa vào LLM. |
| D07 — Pydantic gate | Đạt | Proposal dùng `extra="forbid"`, `strict=True` tại `fulfillment/src/guardrails/react.py:15-33`. Tool args dùng cùng nguyên tắc tại `fulfillment/src/tools/mcp_contract.py:21-22`, được validate ở client `fulfillment/src/tools/mcp_client.py:56-58` và server/execute `fulfillment/src/tools/mcp_contract.py:296-299`. | Phần Pydantic/semantic gate có nền tảng tốt. Cần mở rộng contract theo intent/dataset và plan khi chuyển kiến trúc. |
| D07 — Không retry khi validation fail | Chưa đạt | `Planner.plan()` tại `fulfillment/src/workflows/react.py:126-144` tăng `attempts` và quay lại vòng plan khi proposal không hợp lệ; chỉ dừng khi `attempts >= 2`. Test hiện tại còn kỳ vọng hành vi retry. | Trái trực tiếp quyết định không retry validation. Cần đổi hành vi và test nếu giữ nguyên D07. |
| D08 — Plan toàn bộ trước tool | Chưa đạt | Prompt yêu cầu mỗi lượt chỉ gọi một công cụ tại `fulfillment/src/prompts/system.md:1-3`; `Planner.choose()` chọn một action tại `fulfillment/src/workflows/react.py:155-164`; backend `analyze()` thực thi tuần tự theo router tại `fulfillment/src/agents/analysis.py:357-431`. | Không có plan object toàn bộ, validate plan trước thực thi, ngân sách plan hoặc điều kiện dừng của plan. |
| D09 — Observation phủ định plan thì dừng | Một phần | `InvalidProposal` và `Denied` dừng request tại `fulfillment/src/workflows/chat.py:171-174`; `StopAnalysis` tạo trạng thái dừng tại `fulfillment/src/agents/analysis.py:422-428`. | Hệ thống có dừng khi lỗi/bị cấm/thiếu dữ liệu, nhưng vì không có plan và giả định plan nên chưa thể kiểm tra observation có phủ định plan hay không. |
| D10 — Trả lời một phần kèm giới hạn | Một phần | API có trạng thái `insufficient_data`, `ambiguous_source`, `conflict`, `unavailable` và thông điệp cố định tại `fulfillment/src/api/chat.py:54-62`; nguồn/citation được trả khi phù hợp tại dòng 174-198. | Khi không `ok`, dữ liệu thường bị rút gọn hoặc rỗng; chưa có phần kết quả đã chứng minh, phần còn thiếu và giới hạn kết luận theo cấu trúc rõ ràng. |
| D11 — LLM tổng hợp linh hoạt, guardrail kiểm sau | Khác hướng, chặt hơn | `Planner.answer()` tại `fulfillment/src/workflows/react.py:177-195` bắt LLM chọn đúng một câu trong `answer_options()`; nếu không khớp thì dùng câu đầu tiên. Các câu đóng được tạo tại `fulfillment/src/guardrails/react.py:105-138`. | Không có tổng hợp linh hoạt và không có output guardrail kiểm tra claim tự do. Cách hiện tại giảm rủi ro bịa số nhưng giới hạn khả năng diễn giải. |
| D12 — Redact phần vi phạm | Chưa đạt | Output sai định dạng bị thay bằng câu đóng mặc định; yêu cầu vi phạm bị `forbidden` hoặc `invalid_tool_call`. Không có cơ chế xác định span/claim vi phạm, redact và kiểm tra lại phần còn lại. | Cần thiết kế redaction engine và chính sách khi không tách được phần vi phạm. |
| D13 — Audit tối thiểu trước eval | Một phần | Có `request_id`, audit event, trace span, outcome, model, token và chi phí tại `fulfillment/src/tools/database.py:33-75`, `fulfillment/src/tools/telemetry.py:62-159` và `fulfillment/src/api/chat.py:230-240`. Eval metadata ghi phiên bản prompt/dataset/scorer/policy/code tại `fulfillment/evals/run.py:637-659`. | Chưa ghi đủ intent/route reason, policy decision chi tiết, plan hash, validation result, masking/pseudonym counts, output guardrail findings/redactions và nguyên nhân lỗi theo tầng như audit tối thiểu đã thảo luận. |
| D14 — Lưu masked trace | Chưa đạt | Trace hiện chủ yếu là metadata OTLP/Langfuse, không chứa nội dung đã mask. `Turn.payload` lưu query/data phục vụ hội thoại tại `fulfillment/src/memory/chat.py:25-34` và `fulfillment/src/api/chat.py:200-229`, nhưng đó không phải masked audit trace. | Chưa có masked trace để debug/eval theo D14. Cần tách rõ chat memory, audit trace và eval case. |
| D15 — Giữ masked trace 90 ngày | Chưa đạt | `RETENTION = timedelta(days=30)` tại `fulfillment/src/workflows/retention.py:12` áp dụng cho purge tài liệu đã xóa/staged/rejected. Không thấy purge `trace_outbox` hoặc chat turn theo 90 ngày. | Chưa có vòng đời 90 ngày cho masked trace vận hành. |
| D16 — Eval quyền + rò rỉ dữ liệu | Một phần | Bộ eval có 90 ca, gồm 10 ca access và 24 ca kỳ vọng `forbidden`. Scorer kiểm tra unauthorized tool, policy violation, citation và source integrity tại `fulfillment/evals/evals/evaluate.py:51-104`. Runner quét trường riêng tư/payroll và kiểm tra model input/observation tại `fulfillment/evals/run.py:508-592`. | Nền tảng tốt nhưng chưa phải ma trận role × intent × dataset × cột × thao tác đầy đủ; chưa thấy canary riêng theo role/dataset, kiểm tra tái định danh, liên kết pseudonym, né redaction hoặc red-team đối kháng mở rộng. |
| D17 + D19 — Zero critical gồm sai số liệu nghiêm trọng | Chưa đạt | Scorer có `critical_ids` cho identity, policy violation, unauthorized tool, source integrity, invalid source và unexpected citation tại `fulfillment/evals/evals/evaluate.py:103-104`. `data` mismatch tự nó chưa được xếp critical. CI chỉ chạy `make check`; target này chạy test và eval scorer self-test, không chạy full eval offline/live tại `fulfillment/Makefile:18-33` và `.github/workflows/fulfillment.yml`. | Chưa có release gate zero critical bao phủ sai số liệu nghiêm trọng. Cần định nghĩa materiality, đưa vào scorer và gắn vào CI/release. |
| D18 — Grounding số liệu | Một phần | Phần lớn số liệu được tính xác định ở backend; eval so khớp `expected_data` chính xác tại `fulfillment/evals/evals/evaluate.py:43-55`; câu trả lời đóng giúp tránh LLM bịa số. | Chưa có metric registry/định nghĩa KPI có phiên bản, evidence ledger, provenance cho từng claim, kiểm tra giới hạn kết luận hoặc eval grounding cho output linh hoạt. |
| Governance và versioning | Một phần | Policy hash được tính từ `fields.csv` và `tools.csv` tại `fulfillment/src/memory/chat.py:13-16`; eval metadata ghi hash prompt/dataset/scorer/policy/code. | Chưa rõ quy trình phê duyệt nhãn nhạy cảm, allowlist, định nghĩa chỉ số, tool contract và versioning policy/schema cho vận hành doanh nghiệp. |
| Ngân sách và vận hành | Một phần | Có timeout MCP 10 giây tại `fulfillment/src/tools/mcp_client.py:19`, timeout model 25 giây và retry provider tại `fulfillment/src/agents/factory.py:27-34`, giới hạn attempts của planner. | Chưa thấy rate limit/quota theo actor/role, ngân sách token/cost/thời gian cho toàn request, kill switch tool/dataset/model hoặc chính sách lưu trữ dữ liệu phía LLM provider được khóa thành quyết định. |

## 9. Nhận định kiến trúc

### Điểm mạnh hiện tại cần giữ

- Backend giữ quyền và dữ liệu thô; LLM không nhận rows chi tiết.
- Tool được giới hạn theo role và backend chỉ đưa ra tập action hẹp.
- Pydantic dùng `extra="forbid"` và `strict=True`.
- Kiểm tra quyền diễn ra ở nhiều lớp: request, tool registry, dataset/field policy, payload và observation.
- Tính toán số liệu chủ yếu xác định ở backend, không để LLM tự tính.
- Có audit event, trace metadata, token/cost và policy hash.
- Có bộ eval 90 ca với kiểm tra quyền, tool, citation, artifact và một số dấu hiệu rò rỉ.

### Khác biệt cốt lõi so với kiến trúc đích

Repo hiện tại gần với mô hình **backend workflow xác định + LLM chọn bước/câu trả lời trong tập đóng** hơn là **bounded ReAct lập plan toàn bộ rồi tổng hợp linh hoạt**.

Đây không đơn thuần là thiếu vài guardrail. Nếu giữ nguyên toàn bộ decision log, đây là một thay đổi kiến trúc đáng kể ở bốn điểm:

1. Thu hẹp router xác định xuống discovery đơn giản và chuyển phân tích/mơ hồ sang bounded ReAct.
2. Thêm intent/policy context, plan contract và validate plan trước thực thi; bỏ retry/replan.
3. Mở observation cho LLM thấy dữ liệu chi tiết đã mask/pseudonym, đồng thời tăng mạnh kiểm soát tái định danh.
4. Thay câu trả lời đóng bằng tổng hợp linh hoạt, output guardrail, redaction và grounding theo evidence.

Mỗi thay đổi trên đều làm tăng bề mặt rủi ro so với hệ thống đóng hiện tại. Vì vậy, audit tối thiểu, eval/red-team và zero critical không phải phần bổ sung sau; chúng là điều kiện để thay đổi kiến trúc an toàn.

## 10. Thứ tự khoảng cách đề xuất để thảo luận tiếp

Thứ tự dưới đây chỉ là đề xuất ưu tiên, chưa phải quyết định triển khai:

### P0 — Khóa nền tảng đo lường và an toàn

- Định nghĩa audit event tối thiểu và masked trace 90 ngày.
- Định nghĩa critical, đặc biệt material numeric error.
- Mở rộng eval quyền/rò rỉ và grounding; gắn zero critical vào CI/release.
- Định nghĩa intent, policy decision và evidence/provenance contract.

### P1 — Chuyển lõi điều phối

- Thu hẹp rubric/router xuống discovery đơn giản.
- Thêm plan toàn bộ, validate plan, bỏ retry validation và bỏ replan.
- Chuyển allowlist thành role + intent + dataset tường minh.

### P2 — Mở dữ liệu và output cho LLM

- Thêm observation chi tiết đã mask và pseudonym theo request.
- Thêm tổng hợp linh hoạt, output guardrail và redaction.
- Thêm trả lời một phần kèm phần còn thiếu/giới hạn kết luận.

### P3 — Governance và vận hành doanh nghiệp

- Quy trình phê duyệt policy, nhãn nhạy cảm, metric definition và tool contract.
- Rate limit/quota, ngân sách token/cost/thời gian.
- Chính sách dữ liệu với LLM provider.
- Kill switch cho tool/dataset/model và quy trình sự cố.

## 11. Câu hỏi còn mở

Các điểm sau chưa được chốt trong phiên brainstorm:

1. Lỗi tạm thời của tool read-only/idempotent có được retry có giới hạn không; backoff và ngân sách retry là bao nhiêu?
2. Ai phê duyệt nhãn nhạy cảm của dataset/cột?
3. Ai được thay đổi allowlist, định nghĩa chỉ số và tool contract?
4. Policy, schema, metric definition và tool contract được versioning/phê duyệt như thế nào?
5. Ai được xem masked trace, theo role nào và có cần phê duyệt truy cập đặc biệt không?
6. Rate limit/quota theo actor/role là bao nhiêu?
7. Timeout và ngân sách token/cost/thời gian cho một request là bao nhiêu?
8. Chính sách lưu trữ dữ liệu gửi tới LLM provider là gì?
9. Quy trình tắt khẩn cấp tool/dataset/model khi phát hiện rò rỉ hoặc lỗi hệ thống là gì?
10. Khi output bị redact, có thông báo cho người dùng rằng một phần đã bị lược bỏ không; thông báo ở mức chi tiết nào?
11. Material numeric error được đo bằng ngưỡng tuyệt đối, tương đối, tác động quyết định hay tổ hợp các tiêu chí?
12. Kiến trúc đích áp dụng chỉ cho `fulfillment/` hay cả prototype `app/` và EDI `app/edi/`?
13. Khi triển khai, dùng branch + pull request để duyệt hay có ngoại lệ commit trực tiếp vào `main`?

## 12. Kết luận

Decision log đã đủ rõ để dùng làm mốc đối chiếu kiến trúc. Repo hiện tại có nền tảng an toàn và xác định tốt, nhưng chưa khớp kiến trúc đích ở lõi điều phối, mức dữ liệu LLM được thấy, cách tổng hợp/redact output, masked trace và cổng zero critical.

Bước tiếp theo cần Kenneth chốt là phạm vi và thứ tự xử lý khoảng cách. Trước khi có quyết định đó, không nên tự ý code, tạo issue triển khai hoặc thay đổi hành vi hệ thống chỉ dựa trên bảng gap trong tài liệu này.
