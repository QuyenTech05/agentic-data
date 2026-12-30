# Đối chiếu trước khi triển khai

- **Giao thức.** MCP cung cấp `tools/list` và `tools/call`. Danh mục mang `inputSchema` và server phải kiểm đầu vào, quyền và kết quả. [Đặc tả MCP Tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
- **Kết nối.** `stdio` dùng tiến trình con nên phù hợp với một ứng dụng làm client. Streamable HTTP hỗ trợ server độc lập và nhiều client. [Đặc tả MCP Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- **Thực thi.** Bag of Words tách kiểm tra tham số, thực thi và điều kiện retry tại `ToolRunner.run()`. Áp dụng cách tách này, dùng policy và công thức của Agentic Data. [Bag of Words ToolRunner tại 4d5e8fb](https://github.com/bagofwords1/bagofwords/blob/4d5e8fb29ba4003a459f75a996ec4009b059d481/backend/app/ai/runner/tool_runner.py#L169)
