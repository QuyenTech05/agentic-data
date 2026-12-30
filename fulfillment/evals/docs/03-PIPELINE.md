# 03 · Pipeline nhập liệu và vòng đời tài liệu

[Điểm bắt đầu](../START-HERE.md) · [Quyền chi tiết](04-POLICY.md)

## Danh tính và thời gian

Mỗi file là một tài liệu độc lập. Một loại như HR03 có thể chứa nhiều file, nhiều kỳ. Giữ bản gốc riêng tư và định danh bằng document_id. Không dùng tên file làm khóa.

- Backend gán người upload, phòng và thời điểm nhận. Người dùng xác nhận loại file và kỳ phản ánh. Đối chiếu với nội dung nếu có ngày trong file.
- Lưu các mốc sự kiện theo UTC. Đề xuất múi giờ doanh nghiệp `Asia/Ho_Chi_Minh`. Kỳ nghiệp vụ là khoảng ngày địa phương có cả hai đầu mút.
- Truy vấn chồng kỳ khi `data_from <= end` và `data_to >= start`. Lọc lại ngày ở cấp bản ghi. Không tự phân bổ tỷ lệ nếu báo cáo tổng không tách được theo ngày.
- Không tự chọn file upload muộn nhất làm bản chính thức. Nêu các nguồn được quyền xem và hỏi chọn nếu chồng kỳ gây mâu thuẫn. Nếu nguồn chỉ dùng nội bộ cho KPI, báo thiếu nguồn thống nhất mà không nêu tên file cấm.

## Trạng thái đề xuất

| Từ | Sang | Điều kiện hoặc tác động |
|---|---|---|
| RECEIVED | VALIDATING | Ghi nhận file riêng tư và yêu cầu |
| VALIDATING | REJECTED | Sai định dạng, thiếu trường bắt buộc, vi phạm dữ liệu nhạy cảm hoặc không quét được nội dung cần thiết |
| VALIDATING | REJECTED | Đã có bản giống hệt được công bố trong cùng phòng, loại và kỳ. Ghi mã `duplicate_document` |
| VALIDATING | PENDING_REVIEW | Không có vi phạm chặn, còn cột chưa có policy |
| VALIDATING | PREPARING | Mọi cột hợp lệ, đủ quyết định |
| PENDING_REVIEW | VALIDATING | Duyệt đủ từng cột. Kiểm tra lại đúng file và policy hiện hành |
| PENDING_REVIEW | REJECTED | Đề xuất khi từ chối một cột, yêu cầu sửa và upload lại |
| PREPARING | REJECTED | Một lượt khác vừa công bố bản trùng. Ghi mã `duplicate_document` và dọn dữ liệu chuẩn bị riêng của lượt thất bại |
| PREPARING | PUBLISHED | Dữ liệu hoặc chỉ mục đã sẵn sàng và kiểm tra duy nhất thành công. Chuyển trạng thái và ghi audit cùng giao dịch |
| PREPARING | FAILED | Parser, storage hoặc index lỗi. Không được đọc. Cho thử lại an toàn sau khi sửa lỗi |
| PUBLISHED | TRASHED | Chính tài khoản upload gỡ. Thu hồi truy cập ngay |
| TRASHED | VALIDATING | Chính chủ yêu cầu khôi phục trong hạn, kiểm tra lại trước khi công bố |
| VALIDATING hoặc PREPARING khi khôi phục | TRASHED | Nếu trùng bản đang công bố, trả `duplicate_document` và giữ nguyên hạn dọn ban đầu |
| TRASHED | PURGING → PURGED | Đến hạn 30 ngày, dọn hết dữ liệu và giữ audit tối thiểu |

Catalog, viewer, RAG, chat và tải xuống chỉ dùng PUBLISHED. Chủ thể được phép vẫn có thể xem trạng thái xử lý hoặc giao diện duyệt riêng. Tệp lỗi không có đường tắt sang PUBLISHED.

## Thứ tự kiểm tra đầu vào

1. Xác thực người upload, kiểm tra role sở hữu loại file. Kiểm tra phần mở rộng, MIME và khả năng đọc đúng cấu trúc. XLSX và DOCX phải đúng loại gói. CSV cần kiểm tra encoding, header và số trường.
2. Áp giới hạn dung lượng và thời gian có thể cấu hình. Không thực thi macro, công thức hoặc liên kết ngoài. Đề xuất mẫu MVP chỉ nhận giá trị tĩnh, từ chối thành phần parser không kiểm tra được.
3. Chuẩn hóa header, phát hiện header trống, trùng sau chuẩn hóa, sai kiểu và thiếu trường bắt buộc. Duy trì ánh xạ với vị trí gốc.
4. Quét toàn bộ nội dung bằng Regex và ngữ cảnh. Bao gồm tên, header, mọi ô, sheet ẩn, ghi chú, đoạn và bảng DOCX, header/footer. Không chỉ lấy mẫu. Trường lạ vẫn phải quét.
5. So loại phát hiện với vị trí policy cho phép. CCCD trong HR01.national_id hợp lệ theo mẫu. CCCD trong chức vụ hoặc ghi chú chặn cả file. Không hiển thị lại giá trị đầy đủ trong thông báo lỗi.
6. Nếu đã có bản trùng đang công bố, chặn lần công bố mới. Nếu chỉ còn cột lạ, chính tài khoản upload tự duyệt từng cột và chịu trách nhiệm. Backend kiểm tra `session.user_id == document.uploaded_by`, trạng thái chờ duyệt, hash và cột cho mỗi quyết định. Đồng nghiệp cùng phòng và Agent không được duyệt thay. Dưới mỗi nút duyệt ghi “Tôi chịu trách nhiệm về nội dung cột này và đồng ý chia sẻ với cả bốn phòng ban.” Chỉ các cột mới đã duyệt được chia sẻ với cả bốn phòng ở file này. Không thay đổi policy mặc định.
7. Nạp bảng đã chuẩn hóa hoặc chia đoạn DOCX theo ranh giới quyền. Đính kèm nguồn và kỳ. Chỉ chuyển sang PUBLISHED sau khi mọi điều kiện đạt.

## Retry, trùng và xung đột

Backend tính SHA-256 trên byte của file gốc. Phạm vi kiểm tra bản trùng đề xuất cho MVP gồm `department`, `dataset_type`, `data_from`, `data_to` và `sha256`. Dùng thời điểm nhận và công bố để truy vết. Hai file Excel có cùng các dòng số liệu vẫn có thể khác hash sau khi lưu lại, nên phép tính còn phải kiểm tra khóa nghiệp vụ.

| Tình huống | Cách xử lý |
|---|---|
| Cùng user, cùng key, cùng file và tham số | Trả lại document_id và trạng thái cũ, không tạo thêm job hoặc quyết định |
| Cùng user, cùng key, khác nội dung hoặc kỳ | Báo xung đột |
| Key mới, cùng phòng, loại, kỳ và SHA-256 với bản đang công bố | Kiểm định riêng và chặn công bố trùng. Đổi tên file, tài khoản hay giờ upload vẫn bị chặn |
| Cùng nội dung, kỳ nghiệp vụ khác | Đối chiếu kỳ với nội dung. Nếu hợp lệ, xử lý độc lập và yêu cầu duyệt lại cột mới |
| Cùng kỳ, hai báo cáo khác hash và số liệu mâu thuẫn | E10 trả `ambiguous_source`. Hỏi chọn nguồn được phép trước khi tính |
| Hai lượt cùng công bố hoặc khôi phục bản trùng | Kiểm tra nguyên tử khi ghi trạng thái. Tối đa một bản thành `PUBLISHED` |
| File khác byte, giao dịch lặp | So payment_source và transaction_id cùng dữ liệu đã chuẩn hóa. Chỉ tính một lần khi giống nhau |
| Cùng khóa nhưng khác số tiền | Dừng phép đối soát, báo xung đột. Không ghi đè hoặc coi là giao dịch thứ hai |

## Gỡ, khôi phục và dọn dữ liệu

- Kiểm tra ownership trong giao dịch, cập nhật trạng thái, tăng generation, ghi deleted_at và audit. Ngừng cấp quyền đọc ngay, gồm cả liên kết và lịch sử có dữ liệu nguồn.
- Thu hồi kết quả nhiều nguồn. Tạo lại từ nguồn còn quyền chỉ khi kết quả vẫn có ý nghĩa. Bản người dùng đã tải ra ngoài nền tảng nằm ngoài khả năng thu hồi.
- Đề xuất mốc `purge_at = deleted_at + 30 × 24 giờ`. Khôi phục khi `now < purge_at`. Tại đúng hạn, từ chối khôi phục dù job chưa chạy. Khóa cùng hàng khi restore và purge tranh chấp.
- Job dọn kiểm tra generation và hạn, xóa file, dòng, chunk, vector, kết quả và bản xuất phụ thuộc. Xử lý từng bước lặp lại an toàn. Lỗi một kho thì tiếp tục retry, chưa đánh dấu PURGED.
- Không phục hồi link cũ khi khôi phục. Kiểm tra lại policy và tạo kết quả mới. Giữ audit định danh tối thiểu, không giữ bản sao nội dung trong log.
