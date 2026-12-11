# Kế hoạch triển khai MVP – Harness và base code

Phiên bản 0.3 · Bản nháp · 11/12/2026 · Đi kèm SRS trợ lý phân tích báo cáo tài chính

## 1. Nguyên tắc

- **Tài liệu và hợp đồng dữ liệu trước, code sau.**
- **Harness trước, độ thông minh sau.** Harness là bộ khung quanh LLM: chạy được, quan sát được, kiểm tra được và đo được.
- **Dễ đọc hơn khéo léo.** Python thuần, hàm ngắn, đọc `pipeline.py` là hiểu cả luồng.
- **Chạy được không cần API key** nhờ LLM giả trong test.
- **Chưa tối ưu cho lâu dài.** MVP chưa dùng Celery, Redis, LiteLLM, framework agent hay microservice. So với SRS, các phần này được hoãn lại.
- Triển khai liên tục theo giờ, commit sau mỗi mốc trên nhánh làm việc; tạo issue và PR chuyên nghiệp, không commit trực tiếp vào `main`.
- Hỗ trợ cả Excel, CSV và PDF; chọn thứ tự dựa trên mẫu thực tế.

## 2. Pipeline triển khai

| Bước | Công việc | Xong khi |
| --- | --- | --- |
| 0. Tài liệu và mẫu | README, kiến trúc, hợp đồng dữ liệu, CLAUDE.md, tải 6 báo cáo | Chốt được thứ tự định dạng |
| 1. Khung harness | Config, trace, LLM client, LLM giả, `make check` | CSV mẫu đi hết luồng nạp và hỏi bằng LLM giả |
| 2. Đáp án và eval | Gán nhãn khoảng 10 chỉ tiêu mỗi báo cáo, 100 câu hỏi, script chấm | Có baseline ban đầu và báo cáo phạm vi đã đo |
| 3. Nạp định dạng thật | Parse Excel, CSV, PDF, LLM ánh xạ, validation, duyệt bằng CLI | 6 báo cáo vào database, lỗi được duyệt |
| 4. Hỏi đáp | Nhận diện công ty, chỉ tiêu, kỳ; truy vấn mẫu; nguồn | Câu trả lời khớp số, đơn vị, kỳ, nguồn |
| 5. SQL tự sinh | Sinh SQL trên view chỉ đọc, SQL guard, bật bằng cờ | Có báo cáo so sánh với truy vấn mẫu |
| 6. Đóng gói | Streamlit, Docker Compose, đo thời gian so với thủ công | Người khác clone về chạy được theo README |

Eval được làm ở bước 2 trước khi chỉnh prompt. Baseline ban đầu đo luồng tối thiểu hoặc dữ liệu mẫu và ghi rõ phạm vi; bổ sung kết quả trên báo cáo thật khi parser và hỏi đáp đã sẵn sàng. Nếu báo cáo mẫu là bản scan, đổi doanh nghiệp hoặc bổ sung OCR.

## 3. Thành phần harness

| Thành phần | Nhiệm vụ | Giúp debug thế nào |
| --- | --- | --- |
| `config.py` | Đọc `.env`, một nơi duy nhất | Biết đang dùng model và database nào |
| `schemas.py` | Pydantic cho đầu vào, đầu ra mỗi bước | Sai dữ liệu thì báo lỗi ngay tại bước đó |
| `llm.py` | Nơi duy nhất gọi LLM; timeout, retry, log token | Xem lại được prompt và phản hồi thô |
| LLM giả | Phát lại phản hồi đã lưu | Test nhanh, lặp lại được, không tốn tiền |
| `trace.py` | Ghi kết quả từng bước vào `runs/<run_id>/` | Mở thư mục là thấy lỗi ở bước nào |
| `validate.py`, `sql_guard.py` | Chặn số liệu sai và SQL nguy hiểm | Mỗi lần chặn đều có lý do rõ ràng |
| `eval/run_eval.py` | Chấm trích xuất và SQL trên golden set | So được trước và sau khi sửa |

## 4. Cấu trúc base code

```
finsight/
  README.md
  CLAUDE.md
  Makefile
  docker-compose.yml
  .env.example
  docs/        ARCHITECTURE.md, DATA_CONTRACTS.md, DECISIONS.md, EVAL.md
  prompts/     map_metrics.md, parse_question.md, text_to_sql.md
  app/
    config.py  schemas.py  llm.py  trace.py  db.py  cli.py
    ingest/    pipeline.py  parse.py  map_metrics.py  validate.py  load.py  review.py
    query/     pipeline.py  parse_question.py  templates.py  answer.py
      experimental/  generate_sql.py  sql_guard.py
  data/        synthetic/, golden/
  eval/        run_eval.py
  tests/
  runs/        (không commit)
```

## 5. Code mẫu

Luồng nạp đọc từ trên xuống:

```python
def ingest(path: Path, llm: LLM, db: Database) -> LoadResult:
    trace = Trace(new_run_id())
    raw = trace.step("01_parse", parse, path)
    mapped = trace.step("02_map", map_metrics, raw, llm)
    report = trace.step("03_validate", validate, mapped)
    return trace.step("04_load", load, report, db)
```

Phần ghi vết:

```python
class Trace:
    def __init__(self, run_id: str, root: Path = Path("runs")):
        self.dir = root / run_id
        self.dir.mkdir(parents=True, exist_ok=True)

    def step(self, name, fn, *args):
        try:
            result = fn(*args)
        except Exception:
            error_file = self.dir / f"{name}.error.txt"
            error_file.write_text(traceback.format_exc(), encoding="utf-8")
            raise
        output_file = self.dir / f"{name}.json"
        output_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result
```

## 6. Quy ước code

- Mỗi file một việc, giữ ngắn để đọc hết trong một lần.
- Mỗi bước là một hàm nhận và trả object Pydantic.
- Không `except` rồi bỏ qua lỗi.
- Prompt nằm trong `prompts/`, không viết lẫn trong code.
- Chỉ tách class hoặc thêm lớp trừu tượng khi đã có hai chỗ dùng thật.

## 7. Tài liệu cần viết trước

| File | Nội dung |
| --- | --- |
| README.md | Cài đặt, chạy, các lệnh chính |
| ARCHITECTURE.md | Hai luồng nạp và hỏi, mỗi bước ở file nào |
| DATA\_CONTRACTS.md | Schema từng bước, bảng database, đơn vị tiền |
| EVAL.md | Golden set, cách chấm, ngưỡng đạt |
| DECISIONS.md | Mỗi quyết định một đoạn: chọn gì, vì sao |
| CLAUDE.md | Luật cho trợ lý code |

Bản khởi đầu cho CLAUDE.md:

```markdown
# Quy tắc
- Đọc docs/ARCHITECTURE.md và docs/DATA_CONTRACTS.md trước khi sửa code.
- Đổi schema thì cập nhật DATA_CONTRACTS.md trong cùng commit.
- Chạy `make check` trước khi báo xong.
- Không thêm thư viện hay lớp trừu tượng mới nếu chưa hỏi.
- Không sửa data/golden/ để test được pass.
```

## 8. Chạy và kiểm tra

| Lệnh | Tác dụng |
| --- | --- |
| `make up` | Chạy PostgreSQL bằng Docker Compose |
| `make ingest FILE=...` | Nạp một file |
| `make review` | Duyệt và sửa các giá trị bị đánh dấu |
| `make ask Q="..."` | Hỏi một câu |
| `make check` | Lint và test với LLM giả |
| `make eval` | Chấm bằng LLM thật, ghi báo cáo |

Trước khi merge phải qua `make check`. Khi đổi prompt hoặc model thì chạy thêm `make eval` và so với baseline.
