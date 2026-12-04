import { expect, test, type Page } from "./base";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { show } from "./helpers";

// The perception pass: each main view at 1440 and 390, in both languages, for both audiences, synthetic fixtures only. It writes the pictures and a
// findings file (automatic checks for what the eye would catch) to PERCEPTION_DIR; it asserts nothing about them, so it never fails a run. It is skipped
// unless PERCEPTION_DIR is set. Run with --project=desktop (the viewport is set here).
const dir = process.env.PERCEPTION_DIR;
test.skip(!dir, "set PERCEPTION_DIR to run the perception pass");

// 768 is a tablet; zoom200 is the 1440 desktop at 200 percent browser zoom, which halves the CSS viewport (720 x 450).
const VIEWPORTS = {
  "1440": { width: 1440, height: 900 },
  "768": { width: 768, height: 1024 },
  zoom200: { width: 720, height: 450 },
  "390": { width: 390, height: 844 },
} as const;
const RUN_ID = /stage2_|pvaware|unreleased|estimate-fixture|run_id/i;

async function scan(page: Page, view: string, lang: string, audience: string, vp: string, out: string[]) {
  const tag = `${view} ${vp} ${lang} ${audience}`;
  const found = await page.evaluate(() => {
    const clipped: string[] = [];
    document.querySelectorAll<HTMLElement>("body *").forEach((el) => {
      if (!el.offsetParent || el.children.length > 0) return;
      const text = (el.textContent ?? "").trim();
      if (!text) return;
      const cs = getComputedStyle(el);
      if (cs.position === "absolute" && el.clientWidth <= 1) return; // screen-reader-only text is clipped on purpose
      if (el.scrollWidth > el.clientWidth + 1 && (cs.overflow !== "visible" || cs.textOverflow === "ellipsis"))
        clipped.push(text.slice(0, 60));
    });
    const latin: string[] = [];
    if (document.documentElement.lang === "ja") {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const el = n.parentElement;
        if (!el?.offsetParent && el?.tagName !== "BODY") continue;
        const t = (n.textContent ?? "").trim();
        if (/[A-Za-z]{4,}/.test(t) && !/[\u3040-\u30ff\u3400-\u9fff]/.test(t)) latin.push(t.slice(0, 70));
      }
    }
    return { clipped, latin, html: document.documentElement.outerHTML };
  });
  for (const c of found.clipped) out.push(`${tag}: clipped text "${c}"`);
  for (const l of [...new Set(found.latin)].slice(0, 12)) out.push(`${tag}: Latin text in the JA UI "${l}"`);
  if (audience === "member" && RUN_ID.test(found.html)) out.push(`${tag}: version or run id on a member view`);
}

for (const [vp, size] of Object.entries(VIEWPORTS))
  for (const lang of ["en", "ja"] as const)
    for (const audience of ["member", "internal"] as const) {
      test(`perception ${vp} ${lang} ${audience}`, async ({ page }) => {
        test.setTimeout(120_000);
        await page.setViewportSize(size);
        const out: string[] = [];
        const shots = `${dir}/${vp}-${lang}-${audience}`;
        mkdirSync(shots, { recursive: true });
        const q = `lang=${lang}${audience === "internal" ? "&audience=internal" : ""}`;
        const snap = async (view: string, target?: string) => {
          await page.waitForTimeout(500);
          const file = `${shots}/${view}.png`;
          if (target) await page.getByTestId(target).screenshot({ path: file });
          else await page.screenshot({ path: file });
          await scan(page, view, lang, audience, vp, out);
        };
        const pick = async (key: string) => {
          await show(page, "map");
          const input = page.getByTestId("map-search-input");
          await input.fill(key);
          await page.getByTestId("map-search-result").first().click();
        };
        const ready = async () => {
          // Both maps open at the national scope with nothing selected.
          await expect(page.getByTestId("map-region")).toBeVisible();
        };

        // 1. App shell (the overview).
        await page.goto(`/?${q}`);
        await expect(page.getByTestId("overview")).toBeVisible();
        await snap("1-shell");

        // 2. The net-flow map with its legend (and the two map notes), then the area frame and the time view.
        await page.goto(`/map?${q}`);
        await ready();
        await snap("2-map");
        await show(page, "function");
        await snap("5-area-frame", "function-region");
        await show(page, "time");
        await snap("6-time-view", "time-region");

        // 3. The headroom map, then a station card, then the card of a station with no own series.
        await page.goto(`/map?layer=headroom&${q}`);
        await ready();
        await show(page, "map");
        await snap("3-headroom-map");
        await pick("AREA_A/S02");
        await show(page, "display");
        await snap("4-station-card", "display-region");
        await pick("AREA_C/S16");
        await show(page, "display");
        await snap("4c-no-capacity-card", "display-region");
        await pick("AREA_A/S08");
        await show(page, "display");
        await snap("4b-no-own-series-card", "display-region");
        // The reason is the strip's (the inspector repeats it nowhere): the cell of the side on screen must hold words, neither the dash nor a figure.
        const side = await page.getByTestId("map-region").getAttribute("data-direction");
        const cell = (await page.getByTestId(`strip-figure-${side}`).innerText()).trim();
        if (/^[\s—–-]*$/.test(cell) || /^[-−]?\d/.test(cell))
          out.push(
            `4b ${vp} ${lang} ${audience}: the no-own-series station's ${side} cell is not a reason (${JSON.stringify(cell)})`,
          );

        // 4. The download: the function region with its button, and the file itself.
        await pick("AREA_A/S02");
        await show(page, "function");
        await snap("7-download-control", "function-region");
        const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export").click()]);
        const csv = readFileSync((await download.path())!, "utf-8");
        writeFileSync(`${shots}/7-download-file.csv`, csv);
        if (audience === "member" && RUN_ID.test(csv)) out.push(`7-download ${vp} ${lang} member: run id in the file`);
        writeFileSync(`${shots}/findings.txt`, out.join("\n"));
      });
    }
