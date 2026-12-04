import { describe, expect, it } from "vitest";
import { headroomByArea } from "./headroomByArea";

const units = [{ area: "A" }, { area: "A" }, { area: "B" }];

describe("the count of substations with a value, by area", () => {
  it("on the load side leaves out those a published flow does not set", () => {
    const by = headroomByArea(
      units,
      { values: [1, Number.NaN, 2], reasons: [null, "no-published-flow", null] },
      "load",
    );
    expect(by.get("A")).toEqual({ n: 1, m: 1 });
    expect(by.get("B")).toEqual({ n: 1, m: 1 });
  });
  it("on the load side draws nothing where the reasons are not served, rather than a count over every substation", () => {
    expect(headroomByArea(units, { values: [1, Number.NaN, 2] }, "load").size).toBe(0);
  });
  it("on the generation side counts every substation", () => {
    const by = headroomByArea(units, { values: [1, Number.NaN, 2] }, "reverse");
    expect(by.get("A")).toEqual({ n: 1, m: 2 });
  });
});
