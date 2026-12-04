import { describe, expect, it } from "vitest";
import type { MapCounts } from "@/data/types";
import { reasonLines } from "./noValueReasons";

const has = () => true;
// The real run's demand-side map: 5,968 units, 924 with a value.
const real: MapCounts = {
  units: 5968,
  withValue: 924,
  withoutValue: 5044,
  byReason: { "no-published-flow": 3122, "negative-demand": 1828, "no-covariates": 50, "series-shared": 44 },
};

describe("reasonLines", () => {
  it("for the real reason set, three lines add up to the count, the two 'no series of its own' codes added into one", () => {
    const lines = reasonLines(real, has)!;
    expect(lines).toEqual([
      { code: "no-published-flow", n: 3122 },
      { code: "negative-demand", n: 1828 },
      { code: "series-shared", n: 94 },
    ]);
    expect(lines.reduce((s, l) => s + l.n, 0)).toBe(real.withoutValue);
  });
  it("is null, so only the count shows, when a code is unknown or a unit is unexplained", () => {
    expect(
      reasonLines({ ...real, byReason: { ...real.byReason, "something-new": 4 }, withoutValue: 5048 }, has),
    ).toBeNull();
    expect(
      reasonLines({ ...real, byReason: { ...real.byReason, unexplained: 4 }, withoutValue: 5048 }, has),
    ).toBeNull();
  });
  it("is null when a line has no copy row", () => {
    expect(reasonLines(real, (code) => code !== "negative-demand")).toBeNull();
  });
});
