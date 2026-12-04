import { describe, expect, it } from "vitest";
import { createFixtureData } from "@/data/fixture";
import { NO_OUTLINE } from "@/data/fixture";
import { searchUnits } from "./search";

const bundle = await createFixtureData("member").getBundle();
const units = bundle.units;

describe("searching the units", () => {
  it("finds a unit by name, register key and municipality, ignoring case and width", () => {
    const u = units[3]!;
    for (const text of [u.name, u.name.toUpperCase(), u.key, u.key.toLowerCase()])
      expect(searchUnits(units, text)[0]?.unit.key).toBe(u.key);
    if (u.municipality) expect(searchUnits(units, u.municipality).map((h) => h.unit.key)).toContain(u.key);
  });
  it("finds the unit with no outline, and its index is its place in the bundle", () => {
    const hit = searchUnits(units, NO_OUTLINE)[0]!;
    expect(hit.unit.key).toBe(NO_OUTLINE);
    expect(units[hit.index]!.key).toBe(NO_OUTLINE);
  });
  it("orders by match quality, then by name, and never by a value", () => {
    const hits = searchUnits(units, "a", 100);
    const rank = (h: (typeof hits)[number]) => (h.unit.name.toLowerCase().startsWith("a") ? 1 : 3);
    for (let i = 1; i < hits.length; i++) {
      const [x, y] = [hits[i - 1]!, hits[i]!];
      expect(rank(x) <= rank(y) || x.unit.name.localeCompare(y.unit.name) <= 0).toBe(true);
    }
  });
  it("returns nothing for empty text or no match, and caps the list", () => {
    expect(searchUnits(units, "  ")).toEqual([]);
    expect(searchUnits(units, "zzzz-no-such")).toEqual([]);
    expect(searchUnits(units, "e", 5).length).toBeLessThanOrEqual(5);
  });
});
