import { describe, expect, it } from "vitest";
import { ANCHOR_MARGIN, northAnchor, OVERFLOW_LIMIT } from "./northAnchor";

// The stations' extent of the real register: Okinawa's islands in the south-west, the tip of Hokkaido in the north.
const JAPAN: [number, number, number, number] = [123.81, 24.3225, 146.7083, 45.4065];
const yOf = (lat: number, world: number) =>
  (0.5 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / (2 * Math.PI)) * world;

describe("the north anchor of the national opening", () => {
  it("is used on a 243 px canvas (1045 by 485): Hokkaido's tip sits at the margin and at most a fifth is cut, at the south end", () => {
    const a = northAnchor(JAPAN, 243, { top: 8, bottom: 16 }, 3)!;
    expect(a).not.toBeNull();
    const world = 512 * 2 ** 3;
    // The north edge is ANCHOR_MARGIN px below the top of the canvas.
    const top = yOf(JAPAN[3], world) - yOf(a.lat, world) + 243 / 2;
    expect(top).toBeCloseTo(ANCHOR_MARGIN, 3);
    expect(a.overflow).toBeLessThanOrEqual(OVERFLOW_LIMIT);
    expect(a.overflow).toBeGreaterThan(0);
  });
  it("is not used where the whole country is in, or overflows by a fifth or less (1536 by 639, 390 by 844)", () => {
    expect(northAnchor(JAPAN, 309, { top: 8, bottom: 16 }, 3)).toBeNull();
    expect(northAnchor(JAPAN, 640, { top: 112, bottom: 16 }, 3.2)).toBeNull();
  });
});
