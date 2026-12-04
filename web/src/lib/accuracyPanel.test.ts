import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { accuracyPanel, decimalsOf, fixedOrder, NORTH_TO_SOUTH, round } from "./accuracyPanel";

// The published key numbers themselves: the test reads docs/key_numbers.json, so a figure the build changes is checked against what the panel derives from it.
const kn = JSON.parse(readFileSync("../docs/key_numbers.json", "utf-8"));
const ORDER = ["HOKKAIDO", "TOHOKU", "TEPCO", "CHUBU", "HOKURIKU", "KANSAI", "CHUGOKU", "SHIKOKU", "KYUSHU", "OKINAWA"];
const panel = accuracyPanel(kn, ORDER)!;
const row = (a: string) => panel.areas.find((r) => r.area === a)!;

describe("the accuracy panel's cells", () => {
  it("keeps the order it is given", () => {
    expect(panel.areas.map((a) => a.area)).toEqual(ORDER);
  });
  it("marks the calibration area from the key, and only it", () => {
    expect(panel.areas.filter((a) => a.calibration).map((a) => a.area)).toEqual(["TEPCO"]);
  });
  it("reads an area with no station-level truth as no-truth in both blocks, and still has its monthly ratio", () => {
    expect(row("HOKKAIDO").whole).toEqual({ kind: "no-truth" });
    expect(row("HOKKAIDO").partial).toEqual({ kind: "no-truth" });
    expect(row("HOKKAIDO").monthly?.months).toBe(12);
  });
  it("reads a single comparison as a count only, with no figures", () => {
    expect(row("TOHOKU").whole).toEqual({ kind: "count-only", n: 1 });
  });
  it("reads n of 0 as no comparison, and an area with a median as scored", () => {
    expect(row("CHUBU").whole).toEqual({ kind: "none" });
    expect(row("CHUBU").partial.kind).toBe("scored");
    expect(row("KANSAI").whole.kind).toBe("scored");
  });
  it("sums the headers from the published per-area counts and never mixes the two kinds", () => {
    expect(panel.header.wholeN).toBe(kn.tiers.register.total.T1);
    expect(panel.header.wholeInCalibration).toBe(kn.validation_panel.whole_station.TEPCO.n);
    expect(panel.header.partialN).toBe(
      Object.values(kn.validation_panel.partial as Record<string, { n: number }>).reduce((s, b) => s + b.n, 0),
    );
  });
  it("draws nothing when the build does not publish the panel", () => {
    expect(accuracyPanel({}, ORDER)).toBeUndefined();
    expect(accuracyPanel(undefined, ORDER)).toBeUndefined();
  });
});

describe("the one formatter and the one order", () => {
  it("rounds half away from zero on the decimal digits, the same way for a median and the ends of its range", () => {
    expect(round(1.005, 2)).toBe(1.01);
    expect(round(0.995, 2)).toBe(1);
    expect(round(-1.005, 2)).toBe(-1.01);
    expect(round(12.25, 1)).toBe(12.3);
    // A median between the ends never prints outside them.
    for (const [lo, m, hi] of [
      [0.9, 1.0249, 1.2],
      [0.9951, 0.9951, 1.0049],
    ] as const) {
      expect(round(lo, 2)).toBeLessThanOrEqual(round(m, 2));
      expect(round(m, 2)).toBeLessThanOrEqual(round(hi, 2));
    }
  });
  it("counts the digits a published capture holds", () => {
    expect(decimalsOf(97)).toBe(0);
    expect(decimalsOf(97.5)).toBe(1);
  });
  it("puts the areas north to south whatever order the build lists them, and keeps an unknown area after them", () => {
    expect(fixedOrder([...NORTH_TO_SOUTH].reverse())).toEqual(NORTH_TO_SOUTH);
    expect(fixedOrder(["KYUSHU", "X", "HOKKAIDO"])).toEqual(["HOKKAIDO", "KYUSHU", "X"]);
  });
});

describe("the panel fails closed", () => {
  it("reads an area as having no station-level truth unless the key says it has", () => {
    const withoutTruth = { ...kn, validation_panel: { ...kn.validation_panel, station_level_truth: undefined } };
    const p = accuracyPanel(withoutTruth, ORDER)!;
    expect(p.areas.every((a) => a.whole.kind === "no-truth" && a.partial.kind === "no-truth")).toBe(true);
    const partialTruth = {
      ...kn,
      validation_panel: {
        ...kn.validation_panel,
        station_level_truth: { ...kn.validation_panel.station_level_truth, KANSAI: undefined },
      },
    };
    expect(accuracyPanel(partialTruth, ORDER)!.areas.find((a) => a.area === "KANSAI")!.whole.kind).toBe("no-truth");
  });
});
