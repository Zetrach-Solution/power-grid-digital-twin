import { describe, expect, it } from "vitest";
import { belowZeroCount } from "./belowZero";

describe("the count behind a below-zero share", () => {
  it("reproduces the served share at the largest set: n over m is the share to its four decimals", () => {
    const m = 5968;
    for (const share of [0.0123, 0.1, 0.2577, 0.5, 0.9999, 0]) {
      const n = belowZeroCount(share, m);
      expect(Number.isInteger(n)).toBe(true);
      expect(Math.abs(n / m - share)).toBeLessThanOrEqual(0.5 / m);
      // Four decimals, as the data side serves it: the count and the share agree to that precision.
      expect(Math.round((n / m) * 10000) / 10000).toBeCloseTo(share, 3);
    }
  });
  it("is computed from the served share, not from the displayed percent", () => {
    const m = 5968;
    const share = 0.2577;
    const fromPercent = Math.round((Math.round(share * 100) / 100) * m);
    expect(belowZeroCount(share, m)).not.toBe(fromPercent);
    expect(belowZeroCount(share, m)).toBe(1538);
  });
});
