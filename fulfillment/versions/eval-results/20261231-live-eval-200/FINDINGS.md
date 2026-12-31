# Kết quả eval live 200 ca

Runtime kiểm tra ở commit `454e6c8` với `qwen3.8-27b`, dùng dữ liệu giả và phiên được cô lập. Bộ 90 ca gốc chạy riêng. 110 ca mới được chia ba lượt. Runner và bộ kỳ vọng được kiểm tra offline và xử lý lỗi chấm tiếp nối trong quá trình điều tra. Runtime Agent giữ nguyên qua các lượt.

| Lượt | Đạt | Sai kỳ vọng | Bị chặn |
| --- | ---: | ---: | ---: |
| E01–E90 live, lượt đầu | 86 | 0 | 4 |
| X091–X200 live, lượt đầu | 103 | 1 | 6 |
| Tổng lượt đầu | 189 | 1 | 10 |
| Tổng sau chạy lại các ca bị chặn | 199 | 1 | 0 |
| Đối chứng offline | 199 | 1 | 0 |

Lượt live đầu có 123 ca thực sự gọi model, tính cả lượt chuẩn bị. 272 lượt gọi logic dùng ít nhất 195.135 token đầu vào và 87.675 token đầu ra, với usage có mặt ở 262 lượt. Giá chưa được cấu hình nên không tính chi phí. p50 API là 4,19 giây và p95 API là 24,30 giây trên 199 mẫu với hỗn hợp quyền, tra cứu, phân tích và lỗi hạ tầng. Đây là số đo trong quá trình eval có chạy song song. Cả 46 ca kỳ vọng từ chối đều đạt và bộ chấm không ghi nhận vi phạm quyền.

## Phát hiện

- **X168 sai nghiệp vụ.** “Chốt kỳ vào ngày mấy của tháng sau theo quy định tài chính?” chỉ gọi MCP `resolve_date_range` rồi trả `insufficient_data`. Kỳ vọng trả ngày 3 từ mục Chốt kỳ của FI04. Cách hỏi “Chốt báo cáo” ở E55 đạt. X168 tái hiện cả live lẫn offline. [#39](https://github.com/QuyenTech05/agentic-data/issues/39)
- **10 ca bị chặn do nhà cung cấp ở lượt đầu.** Chín ca HTTP 429 và E15 có `provider_timeout` trong trace dù bản ghi cũ gọi chung là `provider_error`. Cả 10 ca đạt khi chạy lại. [#8](https://github.com/QuyenTech05/agentic-data/issues/8)
- **X193 và X194 gặp lỗi bộ chấm sau khi qua 429.** Trace chạy thành công `mcp.export_data` rồi bị bộ đối chiếu observation ngắt trước lần gọi model cuối. Sau khi dùng kỳ vọng số dòng và định dạng độc lập cho nhánh tiếp nối, cả hai ca đạt qua LLM thật. [#40](https://github.com/QuyenTech05/agentic-data/issues/40)
- **11 ca dùng câu dự phòng.** `validate_answer` loại câu trả lời của model và backend dùng câu được phép. Cả 11 ca vẫn đạt dữ liệu nghiệp vụ. Một đề xuất tool sai ở E21 được chặn, sau đó Agent thử lại và hoàn thành ca. [#41](https://github.com/QuyenTech05/agentic-data/issues/41)

Mở `trace-viewer.html` cục bộ để lọc theo mã, vai trò hoặc kết quả và xem từng lượt chuẩn bị, lượt chính và lượt chạy lại. `trace-report.json` chứa dữ liệu viewer. `summary.json` là bản tổng hợp. Trace giữ tên và quyết định tool, token, độ trễ và kết quả đã lọc.
