import { describe, expect, it } from "vitest";
import { labelledTicks, niceTicks } from "./ticks";

describe("niceTicks", () => {
  it("steps by 1, 2 or 5 times a power of ten and stays inside the range", () => {
    expect(niceTicks(0, 100)).toEqual([0, 50, 100]);
    expect(niceTicks(-16.6, 20)).toEqual([-10, 0, 10, 20]);
    expect(niceTicks(0, 1.2)).toEqual([0, 0.5, 1]);
  });
  it("labels the range's own end when no round tick is near it", () => {
    expect(labelledTicks(-16.6, 20)).toEqual([-16.6, -10, 0, 10, 20]);
    expect(labelledTicks(-9.8, 20)).toEqual([-9.8, 0, 10, 20]);
    expect(Object.is(labelledTicks(-9.8, 20)[1], 0)).toBe(true);
    expect(labelledTicks(0, 100)).toEqual([0, 50, 100]);
  });
  it("labels a range with no extent once, so no two labels share a position", () => {
    expect(labelledTicks(0, 0)).toEqual([0]);
  });
  it("has no ticks for an empty range", () => {
    expect(niceTicks(3, 3)).toEqual([]);
  });
});
