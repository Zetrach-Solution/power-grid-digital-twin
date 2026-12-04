import type { Page } from "./base";

// How a mark is measured on the rendered map (docs/design/spec-shell-control.md, section 5; the measuring rule of Zetrach-Solution/power-grid-dt-history#1462): ink is a pixel within 12 per channel of the active theme's ink
// token (anti-aliased blends do not count), and the map is the canvas only: the toolbar and its strip, the legend, the credit, the search, the inspector and any popover are hidden before it
// is captured.
export const INK_TOLERANCE = 12;
export const MAX_INK_SHARE = 0.1;

/** The ink pixels of a captured map, the number of its pixels, and how many of them differ from another capture when one is given. */
export const measure = async (page: Page, png: string, against?: string) =>
  page.evaluate(
    async ({ png, against, tolerance }) => {
      const probe = document.createElement("div");
      probe.style.color = "hsl(var(--ink))";
      document.querySelector("[data-look=control]")!.appendChild(probe);
      const [r, g, b] = getComputedStyle(probe)
        .color.match(/\d+(\.\d+)?/g)!
        .map(Number);
      probe.remove();
      const pixels = async (src: string) => {
        const img = new Image();
        img.src = `data:image/png;base64,${src}`;
        await img.decode();
        const c = document.createElement("canvas");
        c.width = img.width;
        c.height = img.height;
        const ctx = c.getContext("2d")!;
        ctx.drawImage(img, 0, 0);
        return ctx.getImageData(0, 0, c.width, c.height).data;
      };
      const d = await pixels(png);
      let ink = 0;
      for (let i = 0; i < d.length; i += 4)
        if (
          Math.abs(d[i]! - r!) <= tolerance &&
          Math.abs(d[i + 1]! - g!) <= tolerance &&
          Math.abs(d[i + 2]! - b!) <= tolerance
        )
          ink++;
      let changed = 0;
      if (against) {
        const o = await pixels(against);
        for (let i = 0; i < d.length && i < o.length; i += 4)
          if (d[i] !== o[i] || d[i + 1] !== o[i + 1] || d[i + 2] !== o[i + 2]) changed++;
      }
      return { ink, pixels: d.length / 4, changed };
    },
    { png, against, tolerance: INK_TOLERANCE },
  );

export const captureMap = async (page: Page) => {
  const hide = await page.addStyleTag({
    content: `[data-testid=map-toolbar], [data-testid=size-mark], [data-testid=layer-picker], [data-testid=legend], [data-testid=map-search], [data-testid=finding-strip], .maplibregl-ctrl, [data-testid=peek] { visibility: hidden !important; }`,
  });
  const area = page.locator(".maplibregl-map").first();
  const png = (await area.screenshot()).toString("base64");
  await hide.evaluate((el) => (el as Element).remove());
  return png;
};
