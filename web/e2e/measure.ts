import type { Page } from "@playwright/test";

/**
 * The Designer's measuring helper (docs/design/spec-one-fact-one-place.md section 9, copied as written): it finds the map as the largest canvas and counts the visible text outside it.
 * It is run with the page open at the test viewport. Acceptance 1 and 2 cite it; a figure is only ever compared with one measured by this same text.
 */
export interface Measure {
  vw: number;
  vh: number;
  map: [number, number, number, number] | null;
  share: number | null;
  charsOutside: number;
  charsOverMap: number;
  blocks: number;
}

export const measure = (page: Page): Promise<Measure> =>
  page.evaluate(() => {
    const cs = [...document.querySelectorAll("canvas")]
      .map((c) => c.getBoundingClientRect())
      .sort((a, b) => b.width * b.height - a.width * a.height);
    const c = cs[0];
    const vw = innerWidth;
    const vh = innerHeight;
    let chars = 0;
    let over = 0;
    let blocks = 0;
    const seen = new Set<Element>();
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n: Node | null;
    while ((n = w.nextNode())) {
      const t = (n.textContent ?? "").replace(/\s+/g, " ").trim();
      if (!t) continue;
      const e = n.parentElement!;
      const r = e.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (r.bottom <= 0 || r.top >= vh || r.right <= 0 || r.left >= vw) continue;
      const st = getComputedStyle(e);
      if (st.visibility === "hidden" || st.display === "none" || st.opacity === "0") continue;
      const cx = r.x + r.width / 2;
      const cy = r.y + r.height / 2;
      const inMap = c && cx >= c.x && cx <= c.x + c.width && cy >= c.y && cy <= c.y + c.height;
      if (inMap) {
        over += t.length;
        continue;
      }
      // Clip to the viewport: skip if the element's centre is outside it.
      if (cy > vh || cx > vw) continue;
      chars += t.length;
      if (!seen.has(e)) {
        seen.add(e);
        blocks++;
      }
    }
    return {
      vw,
      vh,
      map: c
        ? ([Math.round(c.x), Math.round(c.y), Math.round(c.width), Math.round(c.height)] as [
            number,
            number,
            number,
            number,
          ])
        : null,
      share: c ? Math.round((1000 * c.width * c.height) / (vw * vh)) / 10 : null,
      charsOutside: chars,
      charsOverMap: over,
      blocks,
    };
  });
