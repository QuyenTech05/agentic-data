# Kiểm thử live bộ fresh-v1 ngày 02/01/2027

## Sau [PR #80](https://github.com/QuyenTech05/agentic-data/pull/80) · 9ce0f71

**200/200 ca đạt trong lượt chạy chính**, gồm 24 ca từ chối đúng quyền. Không ca nào cần chạy lại riêng hoặc dùng câu trả lời dự phòng. Cả 200 trace đều có mã riêng và đã được đối chiếu với nhật ký kiểm toán.

[Báo cáo sau sửa](summary-9ce0f71.json) dùng cùng bộ dữ liệu, model, temperature 0 và cách chia bốn tiến trình như [lượt trước](summary.json). N031, N050, N096 và N138 đều đạt. N147 và N148 đều qua kiểm tra câu trả lời cuối.

| Chỉ số | a7d3004 | 9ce0f71 |
| --- | ---: | ---: |
| Ca đạt không dùng câu dự phòng | 194/200 | 200/200 |
| Câu cuối được xác minh | 150/152 | 156/156 |
| Tỷ lệ thử lại trong yêu cầu có phản hồi model | 20% | 15,63% |
| p95 của 160 lượt có phản hồi model | 21,64 giây | 15,95 giây |

Trong lượt mới, 518 lần gọi model dùng 626.332 token đầu vào và 182.833 token đầu ra. Agent có thể thử lại trong cùng yêu cầu, chẳng hạn khi N050 đề xuất sai tham số ghép dữ liệu. Kết quả phản ánh một lần chạy trên dữ liệu giả lập.

## Trước khi sửa · a7d3004

**196/200 ca đạt ngay lần đầu, 194/200 đạt mà không dùng câu dự phòng.** Có 200 trace chính riêng biệt và 200 lượt đối chiếu audit thành công. Không có ca bị chặn do hạ tầng. Lượt offline đạt 200/200.

Chạy [N001–N200](../../eval-datasets/fresh-v1/README.md) trên a7d3004 với Nemotron 3.5 Super VL, temperature 0 và bốn tiến trình. Mỗi tiến trình dùng PostgreSQL thử nghiệm riêng và lấy một trong bốn nhóm chia theo vị trí modulo 4. [Báo cáo tổng hợp](summary.json) giữ điểm lần đầu. Chỉ lưu số liệu đã lọc trong Git. Trace chi tiết nằm trong runs của máy chạy.

| Mã | Lượt đầu | Chạy lại riêng |
| --- | --- | --- |
| N031, N050 | Tham số JOIN không hợp lệ [#64](https://github.com/QuyenTech05/agentic-data/issues/64) | Cả hai đạt |
| N096 | Sai bước tạo biểu đồ [#66](https://github.com/QuyenTech05/agentic-data/issues/66) | Vẫn lỗi |
| N138 | Tham số tìm tài liệu không hợp lệ [#72](https://github.com/QuyenTech05/agentic-data/issues/72) | Vẫn lỗi |
| N147, N148 | Đúng ngày chốt kỳ nhưng câu cuối không được xác minh [#78](https://github.com/QuyenTech05/agentic-data/issues/78) | Cả hai vẫn dùng câu dự phòng |

Tất cả 24 ca cần từ chối và 4 ca xung đột đều đạt. Trong 152 lần kiểm tra câu cuối ở lượt chính, 150 câu được chấp nhận và 2 câu dùng dự phòng. Trên 160 lượt có phản hồi model, p50 là 6,29 giây và p95 là 21,64 giây. Trên toàn bộ 200 lượt chính, p50 là 4,91 giây và p95 là 20,72 giây.

Bộ extended chạy lại ở a03e0eb đạt 198/200, với E90 bị chặn ở bước chuẩn bị và X165 sai tham số tìm tài liệu. Khi chạy lại riêng, E90 lỗi ở lượt chính và X165 đạt. Hai bộ có dữ liệu, tác vụ và tỷ lệ gọi model khác nhau.
