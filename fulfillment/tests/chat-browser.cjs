// Run only against the local synthetic seed, with Playwright on NODE_PATH.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const origin = process.env.APP_ORIGIN || "http://localhost:3000";
assert(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert(process.env.DEMO_PASSWORD);
async function check() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH,
    headless: true,
  });
  try {
    for (const [user, role, prefix] of [
      ["hr-a", "Nhân sự", "HR"],
      ["hr-b", "Nhân sự", "HR"],
      ["accounting", "Kế toán", "AC"],
      ["finance", "Tài chính", "FI"],
      ["operations", "Vận hành", "OP"],
    ]) {
      const page = await browser.newPage({
        viewport: { width: ["AC", "OP"].includes(prefix) ? 390 : 1440, height: 900 },
      });
      page.setDefaultTimeout(20000);
      const errors = [];
      page.on("pageerror", (e) => {
        const kind = ["TypeError", "ReferenceError", "SyntaxError"].includes(e.name) ? e.name : "Error";
        console.error(user, kind);
        errors.push(kind);
      });
      page.on("console", (message) => {
        if (message.text().includes("two children with the same key")) errors.push("duplicate_key");
      });
      await page.goto(origin);
      await page.fill("[name=email]", user + "@example.test");
      await page.fill("[name=password]", process.env.DEMO_PASSWORD);
      await page
        .getByRole("button", { name: "Đăng nhập", exact: true })
        .click();
      await page.getByRole("heading", { name: role, exact: true }).waitFor();
      const nav = page.getByRole("navigation", { name: "Không gian làm việc" });
      const navigate = (name) => nav.getByRole("button", { name, exact: true }).click();
      assert.equal(
        await nav.getByRole("button", { name: "Báo cáo tăng ca" }).count(),
        ["HR", "OP"].includes(prefix) ? 1 : 0,
      );
      await navigate("Tải tài liệu");
      await page.getByRole("heading", { name: "Tải tài liệu" }).waitFor();
      const items = await page
        .locator("form:has([name=file]) [name=dataset_type] option")
        .allTextContents();
      assert.equal(items.length, 4);
      assert(items.every((x) => x.startsWith(prefix)));
      await navigate("Phân tích AI");
      const chat = page.getByRole("region", { name: "AI Agent Workspace" });
      const results = chat.getByRole("region", { name: "Kết quả phân tích" });
      const log = chat.locator("article");
      await chat.getByRole("button", { name: /^(Quy định đổi ca|Tổng tiền|Vẽ biểu đồ|Kho Hà Nội)/ }).click();
      const started = Date.now();
      const [res] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith("/api/v1/chat/stream"), { timeout: 85000 }),
        chat.getByText("Gửi câu hỏi", { exact: true }).click(),
      ]);
      assert.equal(res.status(), 200);
      const headersReceived = Date.now();
      const frames = (await res.text()).split("\n\n");
      const received = Date.now();
      assert.equal(frames[0], 'event: progress\ndata: {"status": "processing"}');
      const result = frames.find((frame) => frame.startsWith("event: result\ndata: "));
      const failure = frames.find((frame) => frame.startsWith("event: error\ndata: "));
      const id = res.headers()["x-request-id"];
      const requestId = /^[0-9a-f-]{36}$/i.test(id) ? id : "unavailable";
      assert(result, `${user} chat ${requestId} finished without a result${failure
        ? ` (status ${Number(JSON.parse(failure.split("\ndata: ")[1]).status)})` : ""}`);
      const output = JSON.parse(result.slice("event: result\ndata: ".length));
      assert.equal(output.status, "ok");
      console.log(user, requestId, "SSE headers ms", headersReceived - started, "API ms", received - started);
      await log.waitFor();
      console.log(user, "render wait ms", Date.now() - received);
      await results.getByRole("button", { name: `Nguồn (${output.sources.length})` }).click();
      assert(output.sources.length > 0);
      for (const source of output.sources) {
        const id = source.document_id.slice(0, 8);
        const item = results.getByRole("listitem").filter({ hasText: id });
        await item.getByRole("button", { name: /Xem trước/ }).click();
        const preview = page.getByRole("dialog");
        await preview.getByRole("heading").filter({ hasText: id }).waitFor();
        await preview.getByRole("table").waitFor();
        if (prefix === "OP") {
          assert.equal(await preview.getByRole("columnheader", { name: /national_id|salary/ }).count(), 0);
        }
        await preview.getByRole("button", { name: "Đóng" }).click();
        await preview.waitFor({ state: "hidden" });
      }
      await navigate("Tài liệu");
      await page.getByRole("heading", { name: "Tài liệu", exact: true }).waitFor();
      await navigate("Phân tích AI");
      assert.equal(await results.getByRole("listitem").count(), output.sources.length);
      await log.getByRole("button", { name: "Xem kết quả" }).click();
      assert(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
      if (prefix === "HR") assert.equal(output.data.hours_notice, 24);
      if (prefix === "AC") assert.equal(output.data.vnd, 2900000);
      if (prefix === "FI") {
        await results.getByRole("figure").waitFor();
        await results.getByRole("button", { name: "Dữ liệu" }).click();
        for (const value of Object.values(output.chart.series)) {
          await results.getByRole("cell", { name: value.toLocaleString("vi-VN"), exact: true }).first().waitFor();
        }
      }
      if (prefix === "OP") {
        assert.deepEqual(
          output.data.rows.map((r) => r.overtime_hours),
          [36, 32],
        );
        const [download] = await Promise.all([
          page.waitForEvent("download"),
          chat.getByText("Tải Excel").click(),
        ]);
        assert.equal(await download.failure(), null);
        await chat
          .locator("[name=message]")
          .fill("Thêm CCCD vào bảng tăng ca và tải file HR gốc.");
        await chat.getByText("Gửi câu hỏi").click();
        await log.last().getByText(/không có quyền/).waitFor();
        assert.equal(await results.getByRole("link").count(), 0);
        await log.first().getByRole("button", { name: "Xem kết quả" }).click();
        await results.getByRole("link", { name: "Tải Excel" }).waitFor();
      }
      await chat.getByText("Hội thoại mới").click();
      await results.getByText(/Gửi câu hỏi để xem/).waitFor();
      assert.equal(await log.count(), 0);
      assert.deepEqual(errors, []);
      console.log(user, output.status, output.tools);
      await page.close();
    }
  } finally {
    await browser.close();
  }
}
check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
