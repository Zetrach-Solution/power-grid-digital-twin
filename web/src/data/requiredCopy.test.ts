import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "./strings.served";

// A figure is never drawn without the words that say what it is, so where a row is missing the screen drops the figure rather than show it bare. That degrades quietly, so the rows
// each such figure needs are checked here, in both languages: a snapshot that lacks one fails the build instead of showing a bar that has lost its value.
const NEEDED: [string, string][] = [
  ["workbench-controls", "Legend, ramp title, headroom"],
  ["shell", "Map, attribution"],
  ["workbench-controls", "Chart axis, hours of the year"],
];

describe("rows that carry a figure's words", () => {
  for (const [ns, key] of NEEDED)
    for (const lang of ["en", "ja"] as const)
      it(`${ns} / ${key} is served in ${lang}`, () => {
        expect(SERVED_COPY[ns]?.[lang]?.[key], `${ns}/${key}/${lang}`).toBeTruthy();
      });
});
