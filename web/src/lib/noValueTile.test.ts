import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { hslTripletToRgb, type Rgb } from "./color";
import { contrast, noValueColours, renderedMedianColour, type NoValueColours } from "./noValueTile";

// The Designer's rule (tokens.reference.css, Zetrach-Solution/power-grid-dt-history#1444): in the dark theme, on the headroom and net-flow layers, the WCAG contrast of the rendered no-value tile's median colour, hatch
// included, against --map-land must not exceed that of the lowest-contrast value fill (--seq-0 for headroom, --mid for net flow). The tokens are read from the stylesheet the
// frame ships, so a change to any of them is measured. The light theme has no such rule.
const css = readFileSync(new URL("../styles/control.css", import.meta.url), "utf8");
const dark = (() => {
  const i = css.indexOf('[data-look="control"][data-theme="dark"] {');
  expect(i).toBeGreaterThan(-1);
  return css.slice(i, css.indexOf("}", i));
})();
const token = (name: string): Rgb => {
  const m = new RegExp(`${name}: *([^;]+);`).exec(dark);
  const rgb = m ? hslTripletToRgb(m[1]!.replace(/\/\*.*$/, "")) : null;
  expect(rgb, `${name} in the dark block`).not.toBeNull();
  return rgb!;
};
const tile = (fill: Rgb): NoValueColours => ({ fill: [...fill, 255], hatch: token("--mute"), themed: true });
// National zoom (a cell a few pixels wide) to the closest zoom (a large area, full strength).
const SIZES = [
  [4, 0],
  [8, 0],
  [16, 0],
  [24, 0.5],
  [48, 1],
  [96, 1],
  [200, 1],
] as const;

describe("the no-value tile in the dark theme", () => {
  const land = token("--map-land");
  for (const [layer, lowest] of [
    ["headroom", "--seq-0"],
    ["net flow", "--mid"],
  ] as const)
    it(`has no more contrast against the map ground than the lowest-contrast ${layer} fill (${lowest}), at every size the map draws it`, () => {
      const limit = contrast(token(lowest), land);
      for (const [px, share] of SIZES)
        expect(
          contrast(renderedMedianColour(tile(token("--no-value")), px, share), land),
          `${layer}, ${px}px`,
        ).toBeLessThanOrEqual(limit);
    });
  it("bites: a fill with more contrast than the lowest-contrast value fill fails the same measurement", () => {
    const bright: Rgb = [120, 120, 120];
    expect(contrast(renderedMedianColour(tile(bright), 48, 1), land)).toBeGreaterThan(contrast(token("--seq-0"), land));
  });
  it("is the token's own colour for the fill and the hatch, nowhere else", () => {
    expect(noValueColours(null).themed).toBe(false);
  });
});
