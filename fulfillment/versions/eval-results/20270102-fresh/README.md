# Kiểm thử live bộ fresh-v1 ngày 02/01/2027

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
