import { expect, test, type Page } from "./base";
import { open } from "./helpers";

// The right end of the header bar and of the scope bar is never clipped: every control and every line of text in them lies whole inside the bar, from a 1024 px window to 2560, at 100%, 125% and 150%
// browser zoom (the page sees the window's width divided by the zoom), with an account signed in (its line and the sign-out control take the room the language switch needs).
async function signIn(page: Page, account: string) {
  await page.evaluate(async (a) => {
    const path = "/src/auth/session.ts";
    const m = await import(/* @vite-ignore */ path);
    m.setSignedIn({ account: a, signOut: async () => undefined });
  }, account);
}

const WINDOWS = [1024, 1280, 1440, 1707, 1920, 2000, 2560];
const ZOOMS = [1, 1.25, 1.5];

async function clipped(page: Page, bar: string): Promise<string[]> {
  return page.evaluate((sel) => {
    const root = document.querySelector<HTMLElement>(sel)!;
    const box = root.getBoundingClientRect();
    const out: string[] = [];
    root.querySelectorAll<HTMLElement>("*").forEach((el) => {
      const b = el.getBoundingClientRect();
      if (!b.width || !b.height) return;
      const id = el.getAttribute("data-testid") ?? el.tagName.toLowerCase();
      if (b.right > box.right + 0.5 || b.bottom > box.bottom + 0.5)
        out.push(
          `${id} lies outside the bar (right ${Math.round(b.right - box.right)}, bottom ${Math.round(b.bottom - box.bottom)})`,
        );
      const cs = getComputedStyle(el);
      if (
        el.children.length === 0 &&
        el.scrollWidth > el.clientWidth + 1 &&
        (cs.overflow !== "visible" || cs.textOverflow === "ellipsis")
      )
        // A long account name and the search field give way by an ellipsis on purpose; every other text must be whole.
        if (
          el.closest('[data-testid="breadcrumb"], [data-testid="map-search"], [data-testid="signed-in-account"]') ===
            null &&
          id !== "signed-in-account"
        )
          out.push(`${id} cuts its text (${el.scrollWidth} > ${el.clientWidth})`);
    });
    return out;
  }, bar);
}

for (const lang of ["en", "ja"] as const)
  for (const layer of ["net", "headroom"] as const)
    test(`the right end of the header bar and the scope bar is whole at every window and zoom: ${layer}, ${lang}`, async ({
      page,
    }, info) => {
      test.skip(info.project.name !== "desktop", "the sizes are set here");
      // Twenty-one window sizes of a map page: 28-58 s on the CI pool, past 120 s when the shards load the host. Three times the configured budget, which is larger in CI.
      test.slow();
      await open(page, `/map?layer=${layer}&lang=${lang}`);
      await signIn(page, "A Member With A Rather Long Account Name");
      for (const w of WINDOWS)
        for (const z of ZOOMS) {
          const width = Math.round(w / z);
          await page.setViewportSize({ width, height: Math.round(900 / z) });
          // The bars lay themselves out again from a resize observer: two frames after the resize that layout is drawn, and each check is retried until it holds
          // (or its budget ends), not read once after a fixed pause.
          await page.evaluate(
            () => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))),
          );
          const where = `${layer} ${lang} window ${w} at ${Math.round(z * 100)}% (page ${width})`;
          await expect
            .poll(
              () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
              `${where}: page scrolls sideways`,
            )
            .toBeLessThanOrEqual(1);
          await expect.poll(() => clipped(page, '[data-testid="frame-top-bar"]'), `${where}: header bar`).toEqual([]);
          if ((await page.getByTestId("frame-scope-bar").count()) > 0)
            await expect
              .poll(() => clipped(page, '[data-testid="frame-scope-bar"]'), `${where}: scope bar`)
              .toEqual([]);
          await expect
            .poll(async () => {
              const box = await page.getByTestId("lang-switch").boundingBox();
              return box ? box.x + box.width : Number.POSITIVE_INFINITY;
            }, `${where}: the language switch ends inside the window`)
            .toBeLessThanOrEqual(width + 0.5);
        }
    });
