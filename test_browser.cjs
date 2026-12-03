/* Run against a disposable empty instance, with Playwright installed. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
async function check() {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 920 },
    });
    const errors = [];
    page.on("console", (m) => {
      if (m.type() === "error") console.log(m.text());
    });
    page.on("response", (r) => {
      if (r.status() >= 400) console.log(r.status(), r.url());
    });
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(12000);
    const click = (action) =>
      page
        .locator('[data-act="' + action + '"]:visible')
        .first()
        .click();
    await page.goto(process.env.ICF_TEST_URL);
    await page.screenshot({ path: "login-test.png" });
    await click("register");
    await page.waitForSelector("#auth[data-register=true]");
    await page.fill("[name=name]", "test" + Date.now());
    await page.fill("[name=password]", "Test-only-17289");
    await page.click("#auth .primary");
    await click("demo");
    await page.locator(".choice input").nth(1).check();
    await page.locator(".choice input").nth(2).check();
    await page.click("#groups .primary");
    await page.waitForSelector(".paper");
    await page
      .locator(".toc button")
      .filter({ hasText: "试验过程和访视内容" })
      .click();
    await page.locator('.block[data-id="31-0"]').click();
    await page.waitForSelector(".pdf img");
    await page.waitForTimeout(450);
    await page.screenshot({ path: "workspace-test.png" });
    await click("edit");
    await page.locator(".tiptap").fill("家长可以向研究人员提问。");
    await click("save");
    await click("chat");
    await page.fill("#query", "将家长替换为您");
    await page.click("#ask .primary");
    await click("accept");
    await page.waitForFunction(() =>
      document.querySelector("#b31-0")?.innerText.includes("您可以"),
    );
    assert.match(await page.locator("#b31-0").innerText(), /您可以/);
    await click("export");
    const download = page.waitForEvent("download");
    await page.locator("a[download]").click();
    assert.match((await download).suggestedFilename(), /docx$/);
    await page.reload();
    await page.waitForSelector("#b31-0");
    assert.match(await page.locator("#b31-0").innerText(), /您可以/);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.reload();
    await page.waitForSelector(".paper");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    console.log("Browser workflow passed");
  } finally {
    await browser.close();
  }
}
check().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
