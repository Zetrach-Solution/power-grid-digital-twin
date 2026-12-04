import { describe, expect, it } from "vitest";
import { placeOverlay } from "./overlay";

const VIEW = { width: 1000, height: 800 };
const anchor = (left: number, top: number) => ({ left, top, width: 80, height: 30 });
const size = { width: 200, height: 150 };

describe("where an overlay sits", () => {
  it("opens below its anchor when it fits, 8 px away", () => {
    expect(placeOverlay(anchor(100, 100), size, VIEW, "bottom")).toEqual({ left: 100, top: 138 });
  });

  it("flips to the other side when the preferred one does not fit", () => {
    expect(placeOverlay(anchor(100, 700), size, VIEW, "bottom")).toEqual({ left: 100, top: 542 });
    expect(placeOverlay(anchor(900, 300), size, VIEW, "right")).toEqual({ left: 692, top: 300 });
  });

  it("is slid back inside the viewport, 8 px from every edge", () => {
    expect(placeOverlay(anchor(950, 100), size, VIEW, "bottom").left).toBe(792);
    expect(placeOverlay(anchor(-40, 100), size, VIEW, "bottom").left).toBe(8);
    expect(placeOverlay(anchor(100, 790), size, VIEW, "bottom").top).toBeGreaterThanOrEqual(8);
  });

  it("lines up with the anchor by its start, centre or end", () => {
    expect(placeOverlay(anchor(300, 100), size, VIEW, "bottom", "center").left).toBe(240);
    expect(placeOverlay(anchor(300, 100), size, VIEW, "bottom", "end").left).toBe(180);
    expect(placeOverlay(anchor(300, 100), size, VIEW, "right", "center").top).toBe(40);
  });

  it("is pinned to the margin when it is larger than the viewport", () => {
    expect(placeOverlay(anchor(100, 100), { width: 4000, height: 3000 }, VIEW, "bottom")).toEqual({ left: 8, top: 8 });
  });
});
