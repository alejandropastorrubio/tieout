// Opens web/index.html from disk on a phone-sized screen with the network off and
// prints what it finds as JSON. Run by tests/test_page.py when Playwright is installed.
const { chromium, devices } = require("playwright");
(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ ...devices["iPhone 13"], offline: true });
  const page = await ctx.newPage();
  const errors = [], requests = [];
  page.on("pageerror", e => errors.push(String(e)));
  page.on("console", m => m.type() === "error" && errors.push(m.text()));
  page.on("request", r => requests.push(r.url()));
  await page.goto("file://" + process.argv[2]);
  const out = { count: await page.textContent("#count"), answers: {}, links: {} };
  for (const kind of ["lookup", "growth", "margin", "restated", "too early"]) {
    await page.selectOption("#kind", kind);
    await page.locator("#list button").nth(1).click();
    out.answers[kind] = await page.textContent("#detail .answer");
    out.links[kind] = await page.locator('#detail a[href^="https://www.sec.gov/Archives/edgar/data/"]').count();
  }
  // Quarters only, then a growth question about one.
  await page.selectOption("#kind", "growth");
  await page.selectOption("#span", "quarter");
  out.quarters = { count: await page.textContent("#count"), detail: await page.textContent("#detail"),
                   shown: await page.locator("#list .kind").allTextContents() };
  out.overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  // A figure-only question whose figure is negative, opened by its link.
  const neg = await page.evaluate(() => window.TIEOUT_DATA.questions.find(q =>
    q.answer.op === "value" && q.answer.facts.length === 1 && q.answer.facts[0].value < 0));
  if (neg) {
    await page.goto("about:blank");
    await page.goto("file://" + process.argv[2] + "#q" + neg.id);
    out.negative = { value: neg.answer.facts[0].value, question: await page.textContent("#detail h2"),
                     answer: await page.textContent("#detail .answer"), calc: await page.textContent("#detail .calc"),
                     fact: await page.textContent("#detail .fact h2") };
  }
  out.external = requests.filter(u => !u.startsWith("file://"));
  out.errors = errors;
  console.log(JSON.stringify(out));
  await browser.close();
})();
