// Run only against the local synthetic seed, with Playwright on NODE_PATH.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const origin = process.env.APP_ORIGIN || "http://localhost:3000";
assert(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert(process.env.DEMO_PASSWORD);

async function observeChatFrames(page) {
  await page.evaluate(() => {
    const workspace = document.querySelector('section[aria-labelledby="workspace-heading"]');
    const observer = new MutationObserver(() => {
      if (!workspace.querySelector("article")) return;
      window.chatRenderedAt = Date.now();
      observer.disconnect();
    });
    observer.observe(workspace, { childList: true, subtree: true });
    const fetch = window.fetch;
    window.fetch = async (url, ...args) => {
      if (url !== "/api/v1/chat/stream") return fetch(url, ...args);
      window.fetch = fetch;
      const response = await fetch(url, ...args);
      const decoder = new TextDecoder();
      let frames = "";
      const body = response.body.pipeThrough(new TransformStream({
        transform(chunk, controller) {
          frames += decoder.decode(chunk, { stream: true });
          const complete = frames.split("\n\n").slice(0, -1);
          if (complete.some((frame) => /^event: (result|error)\n/.test(frame))) {
            window.chatFrames = { frames: complete, received: Date.now() };
          }
          controller.enqueue(chunk);
        },
        flush() {
          window.chatFrames ??= { frames: [], received: Date.now() };
        },
      }));
      return new Response(body, { status: response.status, headers: response.headers });
    };
  });
}

async function checkTerminalFrame(page, chat, event, data) {
  await page.evaluate(({ event, data }) => {
    const fetch = window.fetch;
    window.fetch = (url, ...args) => {
      if (url !== "/api/v1/chat/stream") return fetch(url, ...args);
      window.fetch = fetch;
      const body = new ReadableStream({
        start(controller) {
          const encoder = new TextEncoder();
          controller.enqueue(encoder.encode('event: progress\ndata: {"status":"processing"}\n\n'));
          // Leave the stream open after the terminal event to simulate delayed transport EOF.
          window.addEventListener("test-chat-terminal", () => {
            controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
          }, { once: true });
        },
      });
      return Promise.resolve(new Response(body, { headers: { "Content-Type": "text/event-stream" } }));
    };
  }, { event, data });
  await chat.locator("[name=message]").fill("Kiểm tra phản hồi chat");
  await chat.getByText("Gửi câu hỏi", { exact: true }).click();
  const processing = chat.getByText("Đang xử lý câu hỏi…", { exact: true });
  await processing.waitFor();
  await page.evaluate(() => window.dispatchEvent(new Event("test-chat-terminal")));
  await processing.waitFor({ state: "hidden", timeout: 2000 });
}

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
      await observeChatFrames(page);
      const started = Date.now();
      const [res] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith("/api/v1/chat/stream"), { timeout: 85000 }),
        chat.getByText("Gửi câu hỏi", { exact: true }).click(),
      ]);
      assert.equal(res.status(), 200);
      const headersReceived = Date.now();
      const id = res.headers()["x-request-id"];
      const requestId = /^[0-9a-f-]{36}$/i.test(id) ? id : "unavailable";
      console.log(user, requestId, "SSE headers ms", headersReceived - started);
      const observed = await page.waitForFunction(() => window.chatFrames, null, { timeout: 180000 });
      const { frames, received } = await observed.jsonValue();
      assert.equal(frames[0], 'event: progress\ndata: {"status": "processing"}');
      const result = frames.find((frame) => frame.startsWith("event: result\ndata: "));
      const failure = frames.find((frame) => frame.startsWith("event: error\ndata: "));
      assert(result, `${user} chat ${requestId} finished without a result${failure
        ? ` (status ${Number(JSON.parse(failure.split("\ndata: ")[1]).status)})` : ""}`);
      const output = JSON.parse(result.slice("event: result\ndata: ".length));
      assert.equal(output.status, "ok");
      console.log(user, "API ms", received - started);
      await log.waitFor();
      const rendered = await page.evaluate(() => window.chatRenderedAt);
      assert(rendered >= received);
      console.log(user, "render after result ms", rendered - received);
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
      if (user === "hr-a") {
        const answer = "Đã nhận kết quả SSE.";
        await checkTerminalFrame(page, chat, "result", { status: "ok", answer, data: {}, sources: [] });
        await log.getByText(answer, { exact: true }).waitFor();
        await checkTerminalFrame(page, chat, "error", { status: 429, retry_after: 5 });
        await chat.getByRole("alert").getByText(/thử lại sau 5 giây/).waitFor();
        assert.equal(await log.count(), 1);
      }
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
