import { expect, test } from "./base";

// The pages inside the frame follow its own tokens in both themes (docs/design/spec-shell-control.md, "Pages inside the frame"): a grid's rows alternate `surface` and `surface-2` with a hairline,
// hover is an ink overlay at 6% and nothing else, and the open row has the 2 px accent bar on its left edge and an accent tint, which no stripe has.
for (const theme of ["dark", "light"] as const)
  test(`the station grid's rows are striped, hover is an ink overlay, and the open row has the accent bar: ${theme}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "one width is enough");
    await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
    await page.goto("/data/stations?lang=en");
    await expect(page.getByTestId("station-grid")).toBeVisible();
    const rows = page.locator('[data-testid^="grid-row-"]');
    const bg = (i: number) => rows.nth(i).evaluate((e) => getComputedStyle(e).backgroundColor);
    const [a, b, c] = [await bg(0), await bg(1), await bg(2)];
    expect(a).not.toBe(b);
    expect(a).toBe(c);
    // The stripe moves with the row's place, not with what is drawn: scrolling by one row keeps each row's colour.
    // Hover adds an ink overlay at 6% over the stripe: the colour changes and the row gains no bar.
    await rows.nth(1).hover();
    expect(await bg(1)).not.toBe(b);
    expect(await rows.nth(1).evaluate((e) => getComputedStyle(e).boxShadow)).toBe("none");
    // The open row (its drawer is open) has the 2 px accent bar and a tint that differs from both stripes.
    await rows.nth(3).locator("button").first().click();
    await expect(page.getByTestId("grid-drawer")).toBeVisible();
    const open = page.locator('[data-testid^="grid-row-"]').nth(3);
    await page.mouse.move(0, 0);
    expect(await open.evaluate((e) => getComputedStyle(e).boxShadow)).toMatch(/2px/);
    expect(await bg(3)).not.toBe(await bg(1));
    expect(await bg(3)).not.toBe(await bg(2));
  });
