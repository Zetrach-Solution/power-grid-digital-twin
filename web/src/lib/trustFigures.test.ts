import { describe, expect, it } from "vitest";
import { trustFigures } from "./trustFigures";

const kn = {
  stations: { headline: 5968 },
  tiers: { register: { total: { T1: 1278, T2: 977, T3: 3695, none: 18 } } },
  capture_fy2024: { within_10pct: 9 },
  regions: 10,
  capture: { tolerance_lower_pct: 90.0, tolerance_upper_pct: 110.0 },
};

describe("trustFigures", () => {
  it("writes the stored 90.0 and 110.0 as 90 and 110, and the counts with the language's separators", () => {
    const en = trustFigures(kn, "en");
    expect([en.lower, en.upper, en.headline, en.compared]).toEqual(["90", "110", "5,968", "1,278"]);
    expect(trustFigures(kn, "ja").headline).toBe("5,968");
  });
  it("leaves a figure the build has not published undefined", () => {
    const f = trustFigures({ stations: { headline: 5968 } }, "en");
    expect(f.compared).toBeUndefined();
    expect(f.lower).toBeUndefined();
    expect(trustFigures(undefined, "en").headline).toBeUndefined();
  });
  it("does not read a string as a figure", () => {
    expect(trustFigures({ regions: "10" }, "en").areas).toBeUndefined();
  });
});
