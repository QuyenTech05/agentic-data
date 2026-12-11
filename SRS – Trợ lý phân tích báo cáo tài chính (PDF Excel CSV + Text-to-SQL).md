# SRS – Trợ lý phân tích báo cáo tài chính (PDF/Excel/CSV + Text-to-SQL)

Phiên bản 0.1 · Bản nháp · 11/12/2026

## 1. Tóm tắt dự án

Hệ thống nhận báo cáo tài chính (BCTC) dạng PDF, Excel, CSV, dùng LLM để trích xuất và chuẩn hóa số liệu vào PostgreSQL, rồi cho người dùng hỏi bằng tiếng Việt. Câu hỏi được chuyển thành SQL chỉ đọc, và mỗi con số trong câu trả lời đều truy được về file gốc.

| Hạng mục | Nội dung |
| --- | --- |
| Vấn đề | Số liệu nằm rải rác trong nhiều file, nhập và đối chiếu thủ công |
| Giải pháp | Pipeline trích xuất, kiểm tra, lưu trữ và Text-to-SQL |
| Phạm vi MVP | 10 doanh nghiệp phi tài chính niêm yết trên HOSE/HNX |
| Thời gian | Khoảng 6 tuần |
| Điểm khác biệt | Kiểm tra bằng ràng buộc kế toán, truy vết nguồn, đo được độ chính xác |

## 2. Bối cảnh vấn đề

Nhà phân tích, kế toán và nhà đầu tư thường phải mở nhiều BCTC, chép số sang Excel rồi mới so sánh được. Cách làm này có các vấn đề sau:

- **Định dạng không đồng nhất:** PDF có text, PDF scan, Excel nhiều sheet, ô gộp, bảng kéo dài nhiều trang.
- **Tên chỉ tiêu và đơn vị khác nhau:** cùng một ý có nhiều cách gọi; số liệu theo đồng, nghìn đồng hoặc triệu đồng.
- **Mẫu biểu thay đổi:** Thông tư 99/2025/TT-BTC thay Thông tư 200/2014/TT-BTC cho năm tài chính bắt đầu từ 01/01/2026, nên chuỗi số liệu nhiều năm trải qua hai bộ mẫu.
- **Dễ sai và khó kiểm:** chép tay dễ nhầm, và khó biết một con số lấy từ đâu.
- **Rào cản kỹ thuật:** người dùng nghiệp vụ thường không viết được SQL.

**Phát biểu bài toán:** làm sao biến các file BCTC không đồng nhất thành dữ liệu có cấu trúc, đáng tin cậy, và cho người không biết SQL khai thác được.

## 3. Mục tiêu và phạm vi

**Mục tiêu**

- Tự động trích xuất ba báo cáo chính: tình hình tài chính (cân đối kế toán), kết quả kinh doanh, lưu chuyển tiền tệ.
- Phát hiện số liệu nghi ngờ và chuyển cho người duyệt.
- Trả lời câu hỏi tra cứu, so sánh, xu hướng và tỷ số tài chính.

**Trong phạm vi**

- File PDF (text và scan), XLSX, CSV.
- BCTC năm và quý của doanh nghiệp phi tài chính.
- Giao diện web, câu hỏi tiếng Việt.

**Ngoài phạm vi**

- Ngân hàng, bảo hiểm, công ty chứng khoán (mẫu biểu riêng).
- Trích xuất thuyết minh BCTC dạng văn bản.
- Khuyến nghị mua bán hoặc dự báo giá cổ phiếu.

## 4. Người dùng và use case

| Vai trò | Quyền | Use case chính |
| --- | --- | --- |
| Analyst | Upload, hỏi đáp, xuất dữ liệu | So sánh doanh thu, lợi nhuận, ROE giữa các doanh nghiệp |
| Reviewer | Thêm quyền duyệt, sửa số liệu | Xử lý các dòng không vượt qua kiểm tra |
| Admin | Quản lý người dùng, từ điển chỉ tiêu | Thêm ánh xạ chỉ tiêu mới, xem log và chi phí |

Ví dụ câu hỏi:

- “Lợi nhuận sau thuế của công ty A trong 3 năm gần nhất là bao nhiêu?”
- “Doanh nghiệp nào có hệ số nợ trên vốn chủ cao nhất năm 2025?”

## 5. Kiến trúc tổng quan

```
Nạp:  Upload -> Phân loại -> Parse/OCR -> LLM ánh xạ -> Validation -> PostgreSQL
                                                          |
                                                          +-> Hàng đợi duyệt

Hỏi:  Câu hỏi -> Chọn metric/bảng -> Sinh SQL -> Kiểm tra SQL -> Chạy -> Trả lời + nguồn
```

| Thành phần | Công nghệ đề xuất |
| --- | --- |
| API và worker | FastAPI, Celery hoặc RQ, Redis |
| Parse tài liệu | Docling, PyMuPDF, openpyxl, pandas |
| OCR | PaddleOCR hoặc vision model |
| LLM | Gọi qua LiteLLM, đầu ra theo schema Pydantic |
| Dữ liệu | PostgreSQL, lưu file gốc trên S3 hoặc MinIO |
| Kiểm tra SQL | sqlglot |
| Giao diện | Streamlit cho MVP, Next.js nếu mở rộng |
| Triển khai | Docker Compose |

## 6. Yêu cầu chức năng

Ưu tiên: **M** là bắt buộc cho MVP, **S** là nên có.

### 6.1 Nạp và trích xuất

| ID | Yêu cầu | Ưu tiên |
| --- | --- | --- |
| FR-01 | Upload PDF, XLSX, CSV; từ chối file sai định dạng hoặc quá dung lượng | M |
| FR-02 | Phát hiện file trùng bằng hash | S |
| FR-03 | Phân loại PDF text hay scan, nhận diện trang chứa bảng BCTC | M |
| FR-04 | Nhận diện doanh nghiệp, kỳ, đơn vị tính, hợp nhất hay riêng lẻ | M |
| FR-05 | Ánh xạ chỉ tiêu về mã chuẩn; Excel/CSV đọc số bằng code, không để LLM chép lại | M |
| FR-06 | Lưu vị trí nguồn của mỗi giá trị (trang hoặc sheet và ô) | M |

### 6.2 Kiểm tra và duyệt

| ID | Yêu cầu | Ưu tiên |
| --- | --- | --- |
| FR-07 | Kiểm tra tổng tài sản bằng tổng nguồn vốn, tổng con bằng tổng cha, số đầu kỳ khớp số cuối kỳ trước | M |
| FR-08 | Đánh dấu giá trị lỗi và đưa vào hàng đợi duyệt | M |
| FR-09 | Reviewer xem file gốc cạnh dữ liệu, sửa và duyệt; lưu lịch sử sửa | M |
| FR-10 | Chỉ dữ liệu đã đạt kiểm tra hoặc đã duyệt mới dùng để trả lời | M |

### 6.3 Hỏi đáp và Text-to-SQL

| ID | Yêu cầu | Ưu tiên |
| --- | --- | --- |
| FR-11 | Từ điển metric định nghĩa tên gọi, đồng nghĩa và công thức tỷ số | M |
| FR-12 | Sinh SQL từ câu hỏi tiếng Việt dựa trên schema và từ điển | M |
| FR-13 | Chỉ cho phép SELECT trên danh sách bảng/view được phép, có LIMIT và timeout | M |
| FR-14 | Tự sửa SQL lỗi tối đa 2 lần | S |
| FR-15 | Hỏi lại khi câu hỏi mơ hồ; báo thiếu dữ liệu thay vì đoán | M |
| FR-16 | Hiển thị bảng kết quả, câu SQL và nguồn | M |
| FR-17 | Vẽ biểu đồ xu hướng, xuất CSV/Excel | S |

## 7. Yêu cầu dữ liệu

| Bảng | Trường chính |
| --- | --- |
| companies | id, ticker, name, industry, exchange |
| documents | id, company\_id, file\_hash, type, period, scope, status |
| metrics | id, code, name\_vi, synonyms, statement\_type |
| metric\_mappings | metric\_id, circular (TT200 hoặc TT99), source\_code, source\_label |
| facts | id, company\_id, metric\_id, period, scope, value\_vnd, document\_id, source\_location, status |
| reviews | fact\_id, old\_value, new\_value, reviewer\_id, reviewed\_at |
| query\_logs | user\_id, question, sql, status, latency\_ms, cost |

Mọi giá trị tiền được quy đổi về đồng và lưu kiểu NUMERIC. Ánh xạ giữa hai thông tư phải được người có chuyên môn kế toán kiểm tra, vì không phải chỉ tiêu nào cũng tương ứng một-một.

## 8. Yêu cầu phi chức năng

Các con số dưới đây là mục tiêu đề xuất, sẽ điều chỉnh sau khi đo thực tế.

| ID | Nhóm | Yêu cầu |
| --- | --- | --- |
| NFR-01 | Hiệu năng | Trả lời câu hỏi dưới 10 giây ở p95 |
| NFR-02 | Hiệu năng | Xử lý một file 50 trang dưới 5 phút |
| NFR-03 | Bảo mật | Tài khoản truy vấn chỉ đọc; phân quyền theo vai trò |
| NFR-04 | Bảo mật | Coi nội dung file là dữ liệu không tin cậy, chống prompt injection |
| NFR-05 | Tin cậy | Job lỗi được thử lại và không tạo bản ghi trùng |
| NFR-06 | Quan sát | Log từng bước, token, chi phí và lỗi |
| NFR-07 | Mở rộng | Đổi được nhà cung cấp LLM, kể cả model chạy nội bộ |

## 9. Tiêu chí nghiệm thu

| Chỉ số | Cách đo | Mục tiêu đề xuất |
| --- | --- | --- |
| Độ chính xác trích xuất, PDF text và Excel/CSV | So từng trường với bộ gán nhãn tay | Từ 97% |
| Độ chính xác trích xuất, PDF scan | Như trên | Từ 90% |
| Lỗi lọt qua validation | Tỷ lệ giá trị sai nhưng được đánh dấu đạt | Dưới 1% |
| Execution accuracy của SQL | 100 câu hỏi có đáp án | Từ 85% |
| An toàn SQL | Bộ câu hỏi tấn công | 0 lệnh ghi được thực thi |

## 10. Rủi ro

| Rủi ro | Cách giảm thiểu |
| --- | --- |
| PDF scan mờ, có dấu đỏ đè số | Validation, hàng đợi duyệt, thử nhiều OCR |
| SQL chạy được nhưng sai nghĩa | Từ điển metric, view dựng sẵn, bộ test hồi quy |
| Nhầm hợp nhất với riêng lẻ, nhầm kỳ | Bắt buộc trường scope và period, hỏi lại khi thiếu |
| Chi phí LLM cao | Chỉ gửi trang cần thiết, cache, định tuyến model |

## 11. Lộ trình

| Tuần | Công việc | Kết quả |
| --- | --- | --- |
| 1 | Thu thập dữ liệu, thiết kế schema, gán nhãn | Bộ test và schema |
| 2 | Parser cho Excel/CSV và PDF text | Dữ liệu đầu tiên trong database |
| 3 | OCR, validation, màn hình duyệt | Pipeline nạp hoàn chỉnh |
| 4 | Từ điển metric, Text-to-SQL, guardrail | API hỏi đáp |
| 5 | Đánh giá và sửa lỗi | Báo cáo độ chính xác |
| 6 | Giao diện, Docker, tài liệu | Bản demo |

## 12. Giả định và câu hỏi mở

**Giả định:** đây là MVP có thể dùng làm portfolio, dữ liệu lấy từ BCTC công bố công khai nên được phép gọi LLM qua API.

**Cần chốt**

- Làm để demo hay triển khai nội bộ cho một doanh nghiệp?
- Có cần chạy model hoàn toàn on-prem không?
- Ngân sách API và hạ tầng là bao nhiêu?
- Ai kiểm tra ánh xạ chỉ tiêu kế toán?
