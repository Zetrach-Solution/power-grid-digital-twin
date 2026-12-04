import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { createFixtureData } from "@/data/fixture";
import { registerCount } from "./registerCount";

const kn = JSON.parse(readFileSync("../docs/key_numbers.json", "utf-8"));

describe("the register's count per area", () => {
  it("the areas' totals sum to the whole, so no unit is dropped or counted twice", async () => {
    const bundle = await createFixtureData("member").getBundle();
    const areas = Object.keys(bundle.areaNames);
    const sum = areas.reduce((s, a) => s + registerCount(bundle.units, [a]), 0);
    expect(sum).toBe(bundle.units.length);
    expect(registerCount(bundle.units, [])).toBe(bundle.units.length);
  });
  it("the served bundle's ten area totals sum to the published headline", async () => {
    const url = process.env.PGDT_BUNDLE_URL;
    if (!url) return; // the served bundle is read where one is reachable (the walk and the build run set it)
    const bundle = await (await fetch(url)).json();
    const areas = Object.keys(bundle.areaNames);
    expect(areas).toHaveLength(10);
    expect(areas.reduce((s: number, a: string) => s + registerCount(bundle.units, [a]), 0)).toBe(kn.stations.headline);
  });
});
