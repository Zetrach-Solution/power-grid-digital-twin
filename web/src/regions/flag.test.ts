import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("the flag is read from the data only", () => {
  it("no region derives a station's flag from its tier or its layer", () => {
    for (const f of [
      "DisplayRegion.tsx",
      "FunctionRegion.tsx",
      "MapRegion.tsx",
      "headroom/HeadroomDisplay.tsx",
      "headroom/HeadroomMap.tsx",
    ]) {
      const src = readFileSync(new URL(`./${f}`, import.meta.url), "utf-8");
      expect(src, f).not.toMatch(/\.tier\b/);
      // The layer decides which map a headroom value belongs to on the data side; a region never uses it to decide a flag.
      expect(src, f).not.toMatch(/\.layer\b/);
    }
  });
  it("the flag line reads rankingEligible and nothing else", () => {
    // The not-counted mark and its reason are the KPI strip's; the inspector no longer repeats them.
    const src = readFileSync(new URL("./NetScope.tsx", import.meta.url), "utf-8");
    expect(src).toMatch(/!unit\.rankingEligible/);
    expect(src).not.toMatch(/\.tier\b|\.layer\b/);
    for (const file of ["../inspector/InspectorFrame.tsx", "../inspector/SelectionSkeleton.tsx"])
      expect(readFileSync(new URL(file, import.meta.url), "utf-8"), file).not.toMatch(/rankingEligible/);
  });
  it("no member path reads the estimate layer: nothing outside the data layer uses `.layer`", () => {
    const root = new URL("../", import.meta.url);
    const files = (readdirSync(root, { recursive: true }) as string[])
      .map((f) => f.split("\\").join("/"))
      .filter((f) => /\.tsx?$/.test(f) && !/\.test\.|^data\/|schema\.d/.test(f));
    expect(files.length).toBeGreaterThan(20);
    for (const f of files)
      expect(readFileSync(new URL(f, root), "utf-8"), f).not.toMatch(/\.layer\b|\blayer\??:\s*Layer/);
  });
});
