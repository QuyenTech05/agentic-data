# 08 · Danh mục tool và chính sách dự kiến

[Điểm bắt đầu](../START-HERE.md) · [Chi tiết từng trường](contracts/fields.csv) · [Quyền từng tool](contracts/tools.csv)

**18 tool dự kiến.** 12 tool dùng chung và 6 tool nghiệp vụ. 17 tool có thể triển khai với dữ liệu giả lập và cấu hình đã kiểm thử. Tool lợi nhuận khách hàng cần thêm quy tắc phân bổ. Không mở tool chỉ vì tên có trong registry.

Quy ước **H** = HR, **K** = Kế toán, **T** = Tài chính, **V** = Vận hành. “Cả bốn” cho phép gọi tool trong phạm vi dữ liệu được cấp cho người gọi.

| Tool | Đầu vào chính → nhiệm vụ và kết quả | Role |
|---|---|---|
| get_current_datetime | Đồng hồ và múi giờ phía server → mốc thời gian hiện tại | Cả bốn |
| resolve_date_range | “Tháng trước” và mốc chuẩn → ngày đầu và cuối kỳ | Cả bốn |
| search_datasets_by_date | Loại file, khoảng ngày → nguồn đã công bố có kỳ giao nhau | Cả bốn |
| list_datasets | Bộ lọc phòng, loại dữ liệu → danh sách nguồn nhìn thấy | Cả bốn |
| get_schema | document_id → cột, kiểu và phép toán được phép | Cả bốn |
| query_data | Nguồn, cột, phạm vi dòng → bảng giới hạn hoặc result_id | Cả bốn |
| filter_data | result_id, điều kiện và sắp xếp → tập con có thứ tự | Cả bốn |
| join_datasets | Hai kết quả và phép ghép đã duyệt → bảng có liên kết nguồn | Cả bốn |
| aggregate_data | Kết quả, nhóm, SUM/COUNT/AVG → bảng tổng hợp từ trường được dùng | Cả bốn |
| search_documents | Câu hỏi, kỳ và bộ lọc → đoạn DOCX, mục và nguồn được phép | Cả bốn |
| generate_chart | result_id, trục, loại biểu đồ → biểu đồ từ dữ liệu hợp lệ | Cả bốn |
| export_data | result_id, trường, định dạng → Excel/CSV mới, trả export_id | Cả bốn |
| calculate_labor_cost_per_order | Kho và tháng → chi phí nhân công trên mỗi đơn hoàn thành | K, T, V |
| calculate_warehouse_productivity | Kho và kỳ → số đơn vị hoàn thành trên giờ công | H, T, V |
| calculate_budget_variance | Kho và kỳ → chi phí thực tế trừ ngân sách | K, T |
| calculate_customer_profitability | Khách hàng và kỳ → lợi nhuận sau phân bổ. Giữ tắt tới khi chốt công thức | T dự kiến |
| calculate_payroll_summary | Kỳ → tổng lương thực nhận trong nhóm được phép | H, K |
| reconcile_payments | Hóa đơn và giao dịch → khớp, thiếu, thừa hoặc xung đột | K |

## Ví dụ quyết định

| Yêu cầu | Kết quả |
|---|---|
| Vận hành xem hồ sơ và giờ tăng ca | Đọc các cột cho phép của HR01 và HR02, ghép theo nhân viên, xuất bảng mới |
| Vận hành chỉ hỏi tên người có lương cao | Chặn ngay điều kiện lọc trên trường lương dù đầu ra chỉ có tên |
| Vận hành hỏi chi phí nhân công/đơn | Backend được dùng HR03 và OP01 trong tool cố định. Không cấp quyền đọc HR03 cho Vận hành |
| Tài chính hỏi tổng lương qua calculate_payroll_summary | Từ chối theo ma trận hiện tại. Muốn mở thêm quyền phải thay policy và test |
| Kế toán đối soát thanh toán | Dùng AC01 và AC02, không được sửa giao dịch nguồn |
| HR hỏi Agent gỡ chính file mình upload | Agent từ chối. Người upload thao tác trong giao diện quản lý file |

## Các chức năng backend không đăng ký làm tool cho LLM

| Chức năng đề xuất | Quy tắc |
|---|---|
| validate_file_format, validate_schema | So định dạng thật và cấu trúc với mẫu của phòng upload |
| detect_sensitive_data, evaluate_ingestion_policy | Quét toàn file. Vi phạm sai vị trí chặn cả file, không có quyền tự bỏ qua |
| submit_human_review, approve_field, publish | Chính tài khoản upload tự duyệt và chịu trách nhiệm về từng cột mới. Backend kiểm tra trùng trước khi công bố |
| download_original | Chỉ phòng sở hữu qua endpoint đã xác thực |
| trash_document, restore_document, purge_expired | Chính người upload gỡ và khôi phục trong hạn. Job xóa sau 30 ngày |
| authorize, audit | Quyết định và ghi nhận tại service cho UI, API, Agent và download |

## Thứ tự xây dựng

Bắt đầu với thời gian, catalog, query, filter, aggregate, JOIN và export để hoàn thành báo cáo tăng ca. Đưa DOCX, biểu đồ và KPI vào sau khi đã có kiểm thử của service. Một yêu cầu không cần gọi đủ mọi tool. Tối ưu số lần gọi khi đã chứng minh kết quả và quyền tương đương.
