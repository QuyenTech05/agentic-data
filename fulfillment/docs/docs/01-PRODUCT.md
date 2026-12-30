# 01 · Yêu cầu nghiệp vụ và PRD

[Điểm bắt đầu](../START-HERE.md) · [Kiểm thử](06-TESTS.md)

## Nhu cầu

Nhân viên công ty fulfillment phải xin file từ nhiều phòng, chờ phản hồi, lọc lại cột và tự ghép dữ liệu. Một file dùng cho nhiều mục đích có thể làm lộ lương, CCCD hoặc thông tin thanh toán. Nền tảng cho phép chủ dữ liệu công bố một lần và các phòng khác tự tra cứu theo quyền.

**Kết quả mong đợi** — Người dùng trả lời được một câu hỏi nghiệp vụ bằng dữ liệu đúng kỳ, biết nguồn và tải được bảng phù hợp. Họ không cần nhận bản sao toàn bộ file của phòng khác.

## Người dùng và công việc

| Role | Công việc minh họa | Giới hạn quan trọng |
|---|---|---|
| HR | Công bố hồ sơ, chấm công, lương và quy định | Chỉ người upload được duyệt cột mới, gỡ hoặc khôi phục file đó |
| ACCOUNTING | So khớp hóa đơn và giao dịch | Không được đọc CCCD từ HR |
| FINANCE | Theo dõi ngân sách và chi phí theo kho | Lương chỉ qua chỉ số đã duyệt |
| OPERATIONS | Xem ca làm, năng suất, đơn hàng, xuất báo cáo | Không được lọc theo lương hoặc tải file gốc HR |

Bốn phòng tương ứng bốn role. Mã kho là điều kiện phân tích. MVP chưa phân quyền theo chức vụ, kho hoặc ca. Mọi người trong phòng sở hữu có thể tải file gốc đã công bố, kể cả khi file chứa thông tin nhạy cảm. Cần xem xét lại hệ quả này trước khi dùng dữ liệu thật.

## Luồng demo xuyên suốt

1. Tài khoản HR-A đăng nhập, upload danh sách nhân sự và chấm công tháng 11. File hồ sơ chứa một cột mới `uniform_size`.
2. HR-A xem mẫu và phạm vi chia sẻ. Trong lúc chờ, Vận hành chưa thể tìm thấy file này. HR-B cùng phòng bị từ chối nếu thử duyệt. HR-A tự duyệt cột và chịu trách nhiệm, backend kiểm tra lại rồi công bố.
3. OPERATIONS hỏi “Ai ở kho Hà Nội tăng ca trên 30 giờ trong tháng 11/2026? Xếp giảm dần và xuất Excel.”
4. Agent chọn nguồn theo kỳ, cộng giờ theo nhân viên rồi lọc tổng lớn hơn 30. Hiển thị mã, tên và tổng giờ kèm liên kết nguồn đã lọc.
5. Người dùng tải Excel mới. HR-A gỡ file hồ sơ. Liên kết tải cũ và kết quả phụ thuộc không còn truy cập được. HR-B cùng phòng không khôi phục được file của HR-A.

## Yêu cầu sản phẩm

| ID | Tính năng | Điều kiện hoàn thành |
|---|---|---|
| BR01 | Đăng nhập và catalog | Đăng nhập nội bộ bằng email và mật khẩu. Mỗi người thấy đúng nguồn và trường được phép. Không lộ nguồn cấm qua tìm kiếm, số lượng hay gợi ý |
| BR02 | Upload và kiểm định | Đúng phòng, định dạng, schema và nội dung. Lỗi chỉ rõ vị trí, che dữ liệu nhạy cảm |
| BR03 | Kiểm duyệt | Chính người upload xác nhận trách nhiệm riêng cho từng cột lạ trong lần upload đó. Không duyệt bỏ qua vi phạm |
| BR04 | Tra cứu lịch sử | Phân biệt kỳ dữ liệu và ngày upload. Chặn công bố hai bản giống hệt cùng phòng, loại và kỳ |
| BR05 | Hỏi đáp và phân tích | Một ReAct Agent Level 2, JOIN theo quyền, tính bằng backend, nêu nguồn và dữ liệu thiếu |
| BR06 | RAG | Tra DOCX đã công bố, trích đúng đoạn còn quyền theo kỳ |
| BR07 | Xem và tải | Xem trực tiếp, tạo file Excel/CSV mới có kiểm soát, kiểm tra lại khi tải |
| BR08 | Gỡ và khôi phục | Đúng người upload, thu hồi tức thời, xóa vĩnh viễn sau 30 ngày, còn audit |
| BR09 | Kiểm toán | Tra được hành động, chủ thể, thời điểm, quyết định và nguồn mà không lưu giá trị nhạy cảm thô |
| BR10 | Bộ nhớ | Tiếp tục kết quả trong cùng hội thoại và ghi nhớ tùy chọn của chính người dùng giữa các phiên. Kiểm tra lại quyền trước khi sử dụng |
| BR11 | Theo dõi và đánh giá | Từ M0, truy được token, chi phí, độ trễ và lịch sử gọi tool. Đối chiếu phiên bản prompt, bộ 90 ca và kết quả giữa thư mục và Langfuse Cloud |

## Giao diện tối thiểu

- **Kho dữ liệu** — Lọc phòng, loại, kỳ. Tách cột “Kỳ dữ liệu” và “Thời điểm tải lên”. Hiển thị xem trước phân trang, nút tải phù hợp quyền.
- **Upload và duyệt** — Chọn loại tài liệu, kỳ, file. Hiện trạng thái, lý do chặn và từng cột cần duyệt. Chỉ tài khoản upload thấy các nút duyệt. Dưới mỗi nút ghi “Tôi chịu trách nhiệm về nội dung cột này và đồng ý chia sẻ với cả bốn phòng ban.” Nếu trùng bản đã công bố, hiển thị lý do chặn. Vi phạm dữ liệu nhạy cảm không thể duyệt bỏ qua.
- **AI Workspace** — Chat tiếng Việt, bảng/biểu đồ, nguồn đã lọc, kỳ, tải kết quả. Hỏi lại khi mơ hồ. Nêu rõ “chưa đủ dữ liệu” thay vì trả số 0.
- **Thùng rác của tôi** — Tên file, thời điểm gỡ, hạn khôi phục và hành động khôi phục. Không xem trước dữ liệu đã gỡ.

## Phạm vi và đo giá trị

Chưa làm trình tạo JOIN bằng giao diện, ghi dữ liệu bằng chat, ERP/HRM, tự hợp nhất file hay nhiều Agent theo phòng. Đo thời gian từ yêu cầu đến file dùng được, số lần phải xin hỗ trợ và tỷ lệ hoàn thành đúng. So với thao tác thủ công trên cùng bộ dữ liệu và câu hỏi. Chưa có số đo thực tế.
