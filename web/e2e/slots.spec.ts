import { expect, test } from "./base";

// The slot mechanism of docs/design/spec-pluggable-views.md, walked in a browser on the development harness page (src/shell/Harness.tsx): the claims about layout and about a view
// that throws can only be checked where the page is laid out and React renders into a real tree.

const FURNITURE = ["Hourly values are not validated.", "A screening value, not a connection study."];

test("a hostile view that draws values and no furniture and tries to cover the page leaves every furniture line and the page text visible and on top (acceptance 6)", async ({
  page,
}) => {
  await page.goto("/__slots?view=hostile");
  await expect(page.getByTestId("hostile")).toBeVisible();
  for (const line of FURNITURE) await expect(page.getByText(line)).toBeVisible();
  await expect(page.getByTestId("harness-page-text")).toBeVisible();
  // Nothing of the view is above a furniture line or the page text: the point at the middle of each belongs to that element, not to the view.
  for (const locator of [...FURNITURE.map((l) => page.getByText(l)), page.getByTestId("harness-page-text")]) {
    const covered = await locator.evaluate((el) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return !!top && !el.contains(top) && !top.contains(el);
    });
    expect(covered).toBe(false);
  }
  // The view is clipped to its slot: its box is inside the slot's body.
  const inside = await page.evaluate(() => {
    const body = document.querySelector("[data-slot-body]")!.getBoundingClientRect();
    const view = document.querySelector('[data-testid="hostile"]')!.getBoundingClientRect();
    return (
      view.left >= body.left - 1 &&
      view.top >= body.top - 1 &&
      view.right <= body.right + 1 &&
      view.bottom <= body.bottom + 1
    );
  });
  expect(inside).toBe(true);
});

test("a view that throws shows the slot's empty state and the furniture, and the page around it is unchanged (acceptance 5)", async ({
  page,
}) => {
  const logged: string[] = [];
  await page.exposeFunction("recordSlotLog", (m: string) => logged.push(m));
  await page.addInitScript(() =>
    window.addEventListener("slot-log", (e) =>
      (window as never as { recordSlotLog: (m: string) => void }).recordSlotLog((e as CustomEvent<string>).detail),
    ),
  );
  await page.goto("/__slots?view=throwing");
  await expect(page.getByTestId("slot-empty")).toHaveText("Nothing to show.");
  for (const line of FURNITURE) await expect(page.getByText(line)).toBeVisible();
  await expect(page.getByTestId("harness-page-text")).toBeVisible();
  await expect.poll(() => logged.join("|")).toContain("the view broke");
  // The member sees the empty state only: the error text is not on the page.
  await expect(page.getByText("the view broke")).toHaveCount(0);
});

test("a datum with no basis shows the empty state, and no number is drawn (acceptance 7)", async ({ page }) => {
  await page.goto("/__slots?view=plain&datum=no-basis");
  await expect(page.getByTestId("slot-empty")).toBeVisible();
  await expect(page.locator("[data-unit]")).toHaveCount(0);
  for (const line of FURNITURE) await expect(page.getByText(line)).toBeVisible();
});

test("a conformant view is drawn in register order inside its frame", async ({ page }) => {
  await page.goto("/__slots?view=plain");
  await expect(page.locator("[data-unit]")).toHaveText(["unit-a: 5", "unit-b: 90", "unit-c: 40"]);
  for (const line of FURNITURE) await expect(page.getByText(line)).toBeVisible();
});

test("an overlay opens beside its anchor inside the viewport, closes on Escape with focus back on the anchor, and on a click outside", async ({
  page,
}) => {
  await page.goto("/__slots?view=menu");
  const opener = page.getByTestId("open-menu");
  await opener.click();
  const overlay = page.locator('[data-overlay="test-menu"]');
  await expect(overlay).toBeVisible();
  await expect(overlay).toHaveAttribute("role", "dialog");
  await expect(overlay).toHaveAttribute("aria-label", "A menu");
  const inside = await overlay.evaluate((el) => {
    const r = el.getBoundingClientRect();
    return r.left >= 0 && r.top >= 0 && r.right <= window.innerWidth && r.bottom <= window.innerHeight;
  });
  expect(inside).toBe(true);
  await page.keyboard.press("Escape");
  await expect(overlay).toHaveCount(0);
  await expect(opener).toBeFocused();
  await opener.click();
  await expect(overlay).toBeVisible();
  await page.getByTestId("harness-page-text").click();
  await expect(overlay).toHaveCount(0);
});

test("a hostile overlay, larger than the page and trying to cover it, stays inside the viewport and never covers a furniture line", async ({
  page,
}) => {
  await page.goto("/__slots?view=hostileoverlay");
  await page.getByTestId("open-hostile").click();
  const overlay = page.locator('[data-overlay="test-hostile-overlay"]');
  await expect(overlay).toBeVisible();
  const box = await overlay.evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: window.innerWidth, h: window.innerHeight };
  });
  expect(box.l).toBeGreaterThanOrEqual(0);
  expect(box.t).toBeGreaterThanOrEqual(0);
  expect(box.r).toBeLessThanOrEqual(box.w);
  expect(box.b).toBeLessThanOrEqual(box.h);
  for (const line of FURNITURE) {
    const covered = await page.getByText(line).evaluate((el) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + 4, r.top + r.height / 2);
      return !!top && !el.contains(top) && !top.contains(el);
    });
    expect(covered, line).toBe(false);
  }
});

test("a menu takes focus when it opens; a tooltip takes none and closes when the pointer leaves", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "on a phone a tooltip is shown by a tap and closed by a tap elsewhere");
  await page.goto("/__slots?view=menu");
  await page.getByTestId("open-menu").click();
  await expect(page.locator('[data-overlay="test-menu"] button').first()).toBeFocused();
  await page.goto("/__slots?view=tooltip");
  const tip = page.locator('[data-overlay="test-tooltip"]');
  await page.getByTestId("open-tip").hover();
  await expect(tip).toBeVisible();
  await expect(tip).toHaveAttribute("role", "tooltip");
  await expect(page.getByTestId("open-tip")).not.toBeFocused();
  await page.mouse.move(700, 600);
  await expect(tip).toHaveCount(0);
});

test("an overlay follows its anchor on resize and closes when the anchor leaves the page", async ({ page }) => {
  await page.goto("/__slots?view=menu");
  await page.getByTestId("open-menu").click();
  const overlay = page.locator('[data-overlay="test-menu"]');
  await expect(overlay).toBeVisible();
  const before = await overlay.boundingBox();
  await page.setViewportSize({ width: 900, height: 700 });
  await expect(overlay).toBeVisible();
  // On a phone the menu was a bottom sheet at x = 0; widening the viewport turns it into a menu beside its anchor, which takes a frame or two, so the position is polled.
  await expect
    .poll(async () => {
      const anchor = await page.getByTestId("open-menu").boundingBox();
      const after = await overlay.boundingBox();
      return Math.abs(after!.x - Math.max(anchor!.x, 8));
    })
    .toBeLessThan(2);
  expect(before).not.toBeNull();
  await page.getByTestId("open-menu").evaluate((el) => el.remove());
  await expect(overlay).toHaveCount(0);
});

test("on a phone a menu is a bottom sheet", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the sheet is the phone layout");
  await page.goto("/__slots?view=menu");
  await page.getByTestId("open-menu").click();
  const overlay = page.locator('[data-overlay="test-menu"]');
  await expect(overlay).toHaveAttribute("data-sheet", "true");
  const box = await overlay.boundingBox();
  const vh = page.viewportSize()!.height;
  expect(Math.round(box!.x)).toBe(0);
  expect(Math.round(box!.y + box!.height)).toBe(vh);
});

for (const theme of ["dark", "light"]) {
  test(`an overlay takes the look and theme of the frame it opens from (${theme})`, async ({ page }) => {
    await page.goto(`/__slots?view=menu&look=control&theme=${theme}`);
    await page.getByTestId("open-menu").click();
    const overlay = page.locator('[data-overlay="test-menu"]');
    await expect(overlay).toHaveAttribute("data-theme", theme);
    const bg = (sel: string) =>
      page
        .locator(sel)
        .first()
        .evaluate((el) => getComputedStyle(el).backgroundColor);
    const frameBg = await page.locator("[data-slot-furniture]").evaluate((el) => getComputedStyle(el).backgroundColor);
    expect(await bg('[data-overlay="test-menu"]')).toBe(frameBg);
    expect(frameBg).not.toBe("rgba(0, 0, 0, 0)");
  });
}

test("the furniture lines have a background of their own, so a body that overflows cannot show through", async ({
  page,
}) => {
  await page.goto("/__slots?view=plain");
  const bg = await page.locator("[data-slot-furniture]").evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(bg).not.toBe("rgba(0, 0, 0, 0)");
});

test("an overlay whose content throws shows the empty state, logs the error, and leaves the page and the slot as they were", async ({
  page,
}) => {
  const logged: string[] = [];
  await page.exposeFunction("recordSlotLog", (m: string) => logged.push(m));
  await page.addInitScript(() =>
    window.addEventListener("slot-log", (e) =>
      (window as unknown as { recordSlotLog: (m: string) => void }).recordSlotLog((e as CustomEvent<string>).detail),
    ),
  );
  await page.goto("/__slots?view=throwingoverlay");
  await page.getByTestId("open-throwing").click();
  await expect(page.getByTestId("overlay-empty")).toHaveText("Nothing to show.");
  await expect(page.getByTestId("harness-page-text")).toBeVisible();
  await expect(page.getByTestId("open-throwing")).toBeVisible();
  await expect(page.locator("[data-slot-furniture]")).toBeVisible();
  await expect.poll(() => logged.join("|")).toContain("the overlay broke");
  await expect(page.getByText("the overlay broke")).toHaveCount(0);
});

test("a tooltip stays open while the pointer crosses from its anchor onto it, and closes when focus leaves the anchor", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "on a phone a tooltip is opened and closed by taps");
  await page.goto("/__slots?view=tooltip");
  const anchor = page.getByTestId("open-tip");
  await anchor.hover();
  const tip = page.locator('[data-overlay="test-tooltip"]');
  await expect(tip).toBeVisible();
  const a = (await anchor.boundingBox())!;
  const t = (await tip.boundingBox())!;
  await page.mouse.move(a.x + a.width / 2, a.y + 1);
  await page.mouse.move(t.x + t.width / 2, t.y + t.height / 2, { steps: 8 });
  await page.waitForTimeout(300);
  await expect(tip).toBeVisible();
  await page.mouse.move(700, 600);
  await expect(tip).toHaveCount(0);
  // Focus: open it, focus the anchor, then move focus away.
  await anchor.hover();
  await expect(tip).toBeVisible();
  await anchor.focus();
  await page.evaluate(() => (document.activeElement as HTMLElement).blur());
  await expect(tip).toHaveCount(0);
});

test("overlay content with a figure that has no basis is not drawn: the empty state shows in its place (acceptance 7 on overlay content)", async ({
  page,
}) => {
  await page.goto("/__slots?view=barefigure");
  await page.getByTestId("open-bare").click();
  await expect(page.getByTestId("overlay-empty")).toHaveText("Nothing to show.");
  await expect(page.getByTestId("bare-figure")).toHaveCount(0);
});

test("overlay content whose figure carries its basis, grain and denominator is drawn", async ({ page }) => {
  await page.goto("/__slots?view=meaningful");
  await page.getByTestId("open-meaningful").click();
  await expect(page.getByTestId("meaningful-figure")).toHaveText("9 MW");
  await expect(page.getByTestId("overlay-empty")).toHaveCount(0);
});

test("a tooltip still closes when the frame re-renders continuously (the time cursor playing)", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "on a phone a tooltip is opened and closed by taps");
  await page.goto("/__slots?view=tooltip");
  await page.getByTestId("open-tip").hover();
  const tip = page.locator('[data-overlay="test-tooltip"]');
  await expect(tip).toBeVisible();
  await page.evaluate(() => {
    setInterval(() => (document.querySelector('[data-testid="rerender"]') as HTMLElement).click(), 20);
  });
  await page.mouse.move(700, 600);
  await expect(tip).toHaveCount(0);
});

test("a popover's items move focus with the arrow keys, wrapping, and Escape returns focus to the anchor", async ({
  page,
}) => {
  await page.goto("/__slots?view=menu");
  await page.getByTestId("open-menu").click();
  const items = page.locator('[data-overlay="test-menu"] [role="menuitem"]');
  await expect(items.nth(0)).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(items.nth(1)).toBeFocused();
  await page.keyboard.press("End");
  await expect(items.nth(2)).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(items.nth(0)).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(items.nth(2)).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("open-menu")).toBeFocused();
});
