# Cách xác minh sau khi triển khai

1. Chạy `make check` trên PostgreSQL pgvector riêng.
2. Gọi trực tiếp MCP bằng tham số sai kiểu, field lạ, tool không có quyền và nguồn đã gỡ. Xác nhận server không chạy hàm nghiệp vụ trong các ca bị chặn.
3. Chạy `make eval-offline` và `make eval-live` với dữ liệu giả. Với E01 xác nhận file Excel và hai dòng tăng ca. Với E04 xác nhận Pre-Agent từ chối trước lượt gọi model. Với E82 xác nhận MCP chạy `generate_chart` và UI hiển thị đúng số liệu.
4. Kiểm tra bốn role qua UI, API và MCP. Kiểm tra lỗi MCP, retry, thu hồi trong khi chat và truy cập link cũ.
