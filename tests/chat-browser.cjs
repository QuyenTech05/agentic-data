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
      const page = await browser.newPage();
      page.setDefaultTimeout(20000);
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("console", (message) => {
        if (message.text().includes("two children with the same key")) errors.push(message.text());
      });
      await page.goto(origin);
      await page.fill("[name=email]", user + "@example.test");
      await page.fill("[name=password]", process.env.DEMO_PASSWORD);
      await page
        .getByRole("button", { name: "Đăng nhập", exact: true })
        .click();
      await page.getByRole("heading", { name: role, exact: true }).waitFor();
      const items = await page
        .locator("form:has([name=file]) [name=dataset_type] option")
        .allTextContents();
      assert.equal(items.length, 4);
      assert(items.every((x) => x.startsWith(prefix)));
      const chat = page
        .locator("section")
        .filter({
          has: page.getByRole("heading", { name: "AI Agent Workspace" }),
        })
        .last();
      await chat.locator("button.bg-muted").click();
      const [res] = await Promise.all([
        page.waitForResponse((r) => r.url().endsWith("/api/v1/chat")),
        chat.getByText("Gửi câu hỏi", { exact: true }).click(),
      ]);
      const output = await res.json();
      assert.equal(output.status, "ok", JSON.stringify(output));
      await chat.locator("article").waitFor();
      if (prefix === "HR") assert.equal(output.data.hours_notice, 24);
      if (prefix === "AC") assert.equal(output.data.vnd, 2900000);
      if (prefix === "FI")
        assert.equal(await chat.locator("figure").count(), 1);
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
        await chat.getByText(/không có quyền/).waitFor();
      }
      await chat.getByText("Hội thoại mới").click();
      assert.equal(await chat.locator("article").count(), 0);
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
