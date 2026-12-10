// Run against a local HTTP server or a deployed Pages site with playwright-core.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");

async function verify() {
  const root = process.argv[2];
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    await page.goto(root);
    await page.getByRole("link", { name: "Live S04 experiment" }).click();
    const run = page.getByRole("button", { name: "Run live query" });
    const select = page.getByLabel("Which batch shipped as S04?");
    const result = page.locator("#live-result");
    const status = page.locator("#live-status");
    // Without a working engine the UI must withhold scores and permit a retry.
    const wasm = "**/relate_bg.wasm";
    await page.route(wasm, route => route.abort());
    await run.click();
    await page.getByText(/The live query failed/).waitFor();
    assert.equal(await result.isVisible(), false);
    await page.unroute(wasm);
    const loaded = page.waitForResponse(r => r.url().endsWith("/relate_bg.wasm") && r.ok());
    await run.click();
    await loaded;
    for (const [batch, scores, unresolved] of [
      ["BLEND-8", [4, 3, 3], 7],
      ["BLEND-9", [3, 4, 4], 7],
      ["SPICE-18", [3, 3, 3], 6],
      ["BLEND-8", [4, 3, 3], 7],
    ]) {
      await select.selectOption(batch);
      await result.waitFor({ state: "visible" });
      assert.deepEqual(await page.locator("#live-scores strong").allTextContents(), scores.map(String));
      assert.ok((await status.innerText()).includes(unresolved + " of 7"));
      const paths = await page.locator("#live-paths li").allTextContents();
      assert.ok(paths.length && paths.every(path => path.includes(batch + " → S04")));
      if (batch === "SPICE-18") {
        assert.deepEqual(paths, ["SPICE-18 → S04 · unflagged origin"]);
      }
      console.log(batch, scores, unresolved + " unresolved");
    }
    await page.setViewportSize({ width: 390, height: 844 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  } finally {
    await browser.close();
  }
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
