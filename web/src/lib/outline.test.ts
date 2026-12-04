import { describe, expect, it } from "vitest";
import { hatchStrength, OUTLINE_FROM_ZOOM, OUTLINE_FULL_ZOOM, outlineAt } from "./outline";

describe("the service-area outline and the no-value hatching by zoom", () => {
  it("has no outline at national zoom and at the threshold", () => {
    expect(outlineAt(4)).toBe(0);
    expect(outlineAt(OUTLINE_FROM_ZOOM)).toBe(0);
  });
  it("fades the outline in between the two zooms, in tenths, never going down as the zoom goes up", () => {
    let last = 0;
    for (let z = OUTLINE_FROM_ZOOM; z <= OUTLINE_FULL_ZOOM; z += 0.05) {
      const o = outlineAt(z);
      expect(o).toBeGreaterThanOrEqual(last);
      expect(o * 10).toBeCloseTo(Math.round(o * 10), 9);
      last = o;
    }
    expect(outlineAt((OUTLINE_FROM_ZOOM + OUTLINE_FULL_ZOOM) / 2)).toBe(0.5);
  });
  it("is the full outline from the full zoom up", () => {
    expect(outlineAt(OUTLINE_FULL_ZOOM)).toBe(1);
    expect(outlineAt(12)).toBe(1);
  });
  it("draws the hatching at 40% at national zoom and in full where the outline is", () => {
    expect(hatchStrength(outlineAt(4))).toBeCloseTo(0.4, 9);
    expect(hatchStrength(outlineAt(OUTLINE_FULL_ZOOM))).toBeCloseTo(1, 9);
  });
});
