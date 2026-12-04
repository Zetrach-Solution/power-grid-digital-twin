import { expect, test } from "./base";

// Layout problems the Designer saw: the Japanese rail label for net flow broke inside its word at 1440 (five characters at 9.5 px are 47.5 px, and the label box was 47 px), and the
// search box's placeholder at 390 was cut off with no sign that it continues.
test("a rail label that is one word of up to five Japanese characters stays on one line at 1440", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "the rail with its text is the wide layout");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?layer=net&lang=ja");
  await page.getByTestId("map-region").waitFor();
  const labels = await page
    .getByTestId("rail")
    .locator("a")
    .evaluateAll((links) =>
      links
        .map(
          (a) => [...a.querySelectorAll("span")].filter((s) => s.textContent?.trim()).pop() as HTMLElement | undefined,
        )
        .filter((s): s is HTMLElement => !!s && s.getBoundingClientRect().width > 0)
        .map((s) => {
          const range = document.createRange();
          range.selectNodeContents(s);
          const lines = new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size;
          return { text: s.textContent!.trim(), lines, chars: [...s.textContent!.trim()].length };
        }),
    );
  expect(labels.length).toBeGreaterThan(0);
  for (const l of labels) if (l.chars <= 5) expect(l.lines, `${l.text} is on one line`).toBe(1);
});

test("the headroom rail label breaks between its kanji part and its katakana word at 1440", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the rail with its text is the wide layout");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?layer=headroom&lang=ja");
  await page.getByTestId("map-region").waitFor();
  const label = page
    .getByTestId("rail")
    .getByRole("link", { name: /\u63a5\u7d9a\u4f59\u5730/ })
    .locator("span")
    .last();
  const lines = await label.evaluate((s) => {
    const text = s.textContent!.trim();
    const range = document.createRange();
    const tops: number[] = [];
    const out: string[] = [];
    const node = s.firstChild!;
    for (let i = 0; i < text.length; i++) {
      range.setStart(node, i);
      range.setEnd(node, i + 1);
      const top = Math.round(range.getClientRects()[0]!.top);
      if (tops.length === 0 || top !== tops.at(-1)) {
        tops.push(top);
        out.push("");
      }
      out[out.length - 1] += text[i]!;
    }
    return out;
  });
  expect(lines).toEqual(["\u63a5\u7d9a\u4f59\u5730", "\u30de\u30c3\u30d7"]);
});

test("the search box's placeholder ends in an ellipsis where it is longer than the box", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the phone's narrow box");
  await page.goto("/map?layer=net&lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const input = page.getByTestId("map-search-input");
  expect(await input.evaluate((e) => getComputedStyle(e).textOverflow)).toBe("ellipsis");
});
