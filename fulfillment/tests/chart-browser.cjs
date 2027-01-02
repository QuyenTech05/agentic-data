// Exercise the real workspace with the frozen E82 payload and synthetic session.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const fixture = fs.readFileSync(path.join(__dirname,
  "../versions/eval-datasets/mvp-v1/docs/examples/agent-cases.jsonl"), "utf8")
  .trim().split("\n").map(JSON.parse).find(c => c.id === "E82");

async function check() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
  try {
    for (const width of [390, 1440]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      await page.route("**/api/v1/**", route => {
        const url = new URL(route.request().url());
        if (url.pathname.endsWith("/me"))
          return route.fulfill({ json: { user_id: "fixture", role: fixture.role } });
        if (url.pathname.endsWith("/chat/stream")) {
          const chart = fixture.expected_data;
          const result = { status: "ok", data: chart, chart, sources: [], answer: "Ngân sách" };
          return route.fulfill({ contentType: "text/event-stream",
            body: "event: result\ndata: " + JSON.stringify(result) + "\n\n" });
        }
        return route.fulfill({ json: { items: [], filters: [] } });
      });
      await page.goto(process.env.APP_ORIGIN || "http://localhost:3000");
      await page.getByRole("button", { name: "Phân tích AI", exact: true }).click();
      await page.locator("[name=message]").fill(fixture.query);
      await page.getByText("Gửi câu hỏi", { exact: true }).click();
      const chart = page.getByRole("figure", { name: "Biểu đồ cột" });
      await chart.waitFor();
      assert.equal(await chart.count(), 1);
      for (const [key, value] of Object.entries(fixture.expected_data.series)) {
        const bar = chart.locator(":scope > div").filter({ hasText: key });
        assert.equal((await bar.locator("b").innerText()).replace(/\D/g, ""), String(value));
        assert.ok((await bar.locator("div").boundingBox()).height > 0);
      }
      await page.close();
      console.log("E82 passed", width);
    }
  } finally {
    await browser.close();
  }
}
check().catch(error => { console.error(error); process.exitCode = 1; });
