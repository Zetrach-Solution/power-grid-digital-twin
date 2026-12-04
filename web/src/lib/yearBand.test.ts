import { describe, expect, it } from "vitest";
import { dailyBand } from "./yearBand";

describe("the daily band of an hourly year", () => {
  it("takes the minimum, maximum and median of each day's 24 hours", () => {
    const hourly = Float32Array.from({ length: 48 }, (_, i) => (i < 24 ? i : 100 + (i - 24) * 2));
    const b = dailyBand(hourly);
    expect(Array.from(b.min)).toEqual([0, 100]);
    expect(Array.from(b.max)).toEqual([23, 146]);
    expect(Array.from(b.median)).toEqual([11.5, 123]);
  });
  it("leaves a day with no finite hour as NaN, and ignores a partial day at the end", () => {
    const hourly = [...Array(24).fill(Number.NaN), 1, 2, 3];
    const b = dailyBand(hourly);
    expect(b.min.length).toBe(1);
    expect(Number.isNaN(b.min[0]!)).toBe(true);
  });
});
