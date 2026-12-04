import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import { createI18n } from "@/i18n";
import { accuracyPanel, fixedOrder, NORTH_TO_SOUTH } from "./accuracyPanel";
import { bandSide, CHECK_TEXT_ROW, checkText, checkTextRow, coverageRows, coverageState } from "./monitoring";

// Monitoring's coverage grid (docs/design/spec-monitoring.md, acceptance 3): ten rows in the fixed order whatever the data, the state from one rule, the two counts apart,
// words (never 0) where an area has no station-level truth. The figures here are invented, in the shape the build publishes.

const truth = Object.fromEntries(NORTH_TO_SOUTH.map((a) => [a, a !== "HOKKAIDO"]));
const KEY = {
  validation_panel: {
    min_for_median: 5,
    small_count_below: 20,
    calibration_area: Object.fromEntries(NORTH_TO_SOUTH.map((a) => [a, a === "TEPCO"])),
    station_level_truth: truth,
    whole_station: {
      TOHOKU: { n: 3 },
      TEPCO: { n: 120, r_median: 0.8, cv_rmse_median: 40 },
      CHUBU: { n: 0 },
      HOKURIKU: { n: 0 },
      KANSAI: { n: 16, r_median: 0.7, cv_rmse_median: 115 },
      CHUGOKU: { n: 0 },
      SHIKOKU: { n: 0 },
      KYUSHU: { n: 0 },
      OKINAWA: { n: 25, r_median: 0.6, cv_rmse_median: 300 },
    },
    partial: {
      CHUBU: { n: 28, r_median: 0.3, cv_rmse_median: 117 },
      HOKURIKU: { n: 13, r_median: 0.4, cv_rmse_median: 259 },
      KANSAI: { n: 216, r_median: 0.7, cv_rmse_median: 132 },
      CHUGOKU: { n: 35, r_median: 0.6, cv_rmse_median: 163 },
      SHIKOKU: { n: 4 },
      KYUSHU: { n: 47, r_median: 0.5, cv_rmse_median: 370 },
    },
    monthly_ratio: Object.fromEntries(
      NORTH_TO_SOUTH.map((a) => [a, { median: 1, min: 0.9, max: 1.1, n_months: a === "OKINAWA" ? 11 : 12 }]),
    ),
  },
};

/** The build's areas in a scrambled order, so the grid's order is the fixed one and not the data's. */
const shuffled = [
  "KYUSHU",
  "TEPCO",
  "OKINAWA",
  "HOKKAIDO",
  "SHIKOKU",
  "CHUBU",
  "KANSAI",
  "TOHOKU",
  "CHUGOKU",
  "HOKURIKU",
];

describe("the coverage grid", () => {
  const rows = coverageRows(accuracyPanel(KEY, fixedOrder(shuffled))!);
  it("has ten rows, north to south, whatever order the build lists the areas in", () => {
    expect(rows.map((r) => r.area)).toEqual(NORTH_TO_SOUTH);
  });
  it("derives each state by the one rule, in its order", () => {
    const state = Object.fromEntries(rows.map((r) => [r.area, r.state]));
    expect(state).toEqual({
      HOKKAIDO: "no-truth",
      TOHOKU: "compared",
      TEPCO: "calibration",
      CHUBU: "partial-only",
      HOKURIKU: "partial-only",
      KANSAI: "compared",
      CHUGOKU: "partial-only",
      SHIKOKU: "partial-only",
      KYUSHU: "partial-only",
      OKINAWA: "compared",
    });
  });
  it("puts the calibration area first in the rule: calibration wins over every count", () => {
    expect(rows.filter((r) => r.calibration).map((r) => r.area)).toEqual(["TEPCO"]);
  });
  it("writes no-truth in words in both count cells, never 0", () => {
    const hokkaido = rows.find((r) => r.area === "HOKKAIDO")!;
    expect(hokkaido.whole).toEqual({ kind: "no-truth" });
    expect(hokkaido.partial).toEqual({ kind: "no-truth" });
  });
  it("keeps the two counts apart, and marks a count below the key's small-count threshold", () => {
    const kansai = rows.find((r) => r.area === "KANSAI")!;
    expect(kansai.whole).toEqual({ kind: "count", n: 16, small: true });
    expect(kansai.partial).toEqual({ kind: "count", n: 216, small: false });
    expect(rows.find((r) => r.area === "TOHOKU")!.whole).toEqual({ kind: "count", n: 3, small: true });
    expect(rows.find((r) => r.area === "CHUBU")!.whole).toEqual({ kind: "count", n: 0, small: false });
  });
  it("gives the months compared from the monthly-ratio basis", () => {
    expect(rows.find((r) => r.area === "OKINAWA")!.months).toBe(11);
  });
});

describe("the state rule on mixed cases", () => {
  const panel = (whole: unknown, partial: unknown, opts: { calibration?: boolean; truth?: boolean } = {}) =>
    accuracyPanel(
      {
        validation_panel: {
          min_for_median: 5,
          calibration_area: { X: opts.calibration ?? false },
          station_level_truth: { X: opts.truth ?? true },
          whole_station: { X: whole },
          partial: { X: partial },
        },
      },
      ["X"],
    )!.areas[0]!;
  it("calibration, then no truth, then whole-station above zero, then partial only", () => {
    expect(coverageState(panel({ n: 0 }, { n: 0 }, { calibration: true }))).toBe("calibration");
    expect(coverageState(panel({ n: 9 }, { n: 9 }, { truth: false }))).toBe("no-truth");
    expect(coverageState(panel({ n: 1 }, { n: 50 }))).toBe("compared");
    expect(coverageState(panel({ n: 0 }, { n: 2 }))).toBe("partial-only");
  });
  it("gives no state to an area with truth and no comparison of either kind, and leaves its row out rather than invent a fifth", () => {
    expect(coverageState(panel({ n: 0 }, undefined))).toBeUndefined();
  });
});

describe("the tolerance band", () => {
  it("says inside or outside, ends included, and nothing where either value is not published", () => {
    expect(bandSide(104, [90, 110])).toBe("inside");
    expect(bandSide(90, [90, 110])).toBe("inside");
    expect(bandSide(110, [90, 110])).toBe("inside");
    expect(bandSide(126, [90, 110])).toBe("outside");
    expect(bandSide(undefined, [90, 110])).toBeUndefined();
    expect(bandSide(100, undefined)).toBeUndefined();
  });
});

// A check result's producer text in the page's language (Zetrach-Solution/power-grid-dt-history#1808): the producer writes English, the served copy's English row is that text verbatim, and the page draws the row of
// its language with the served figures. The texts below are the producers' own shapes (dt/publish/check_result.py, db/pub/restore_check.py); their figures are invented.
describe("the producer text of a check result", () => {
  const ja = createI18n(SERVED_COPY, {}, "ja");
  const en = createI18n(SERVED_COPY, {}, "en");
  const rows = SERVED_COPY.workbench!;
  const key = (rest: string) => `${CHECK_TEXT_ROW}, ${rest}`;
  const fill = (row: string, values: Record<string, string>) => row.replace(/\{(\w+)\}/g, (_, n: string) => values[n]!);
  const FRESH = "freshness.loaded_vs_published";

  it("has a Japanese row for every English row, with the same placeholders", () => {
    const names = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    const keys = Object.keys(rows.en!).filter((k) => k.startsWith(`${CHECK_TEXT_ROW}, `));
    expect(keys.length).toBeGreaterThan(0);
    for (const k of keys) {
      expect(rows.ja![k], k).toBeTruthy();
      expect(names(rows.ja![k]!), k).toEqual(names(rows.en![k]!));
    }
  });

  it("draws a sentence of a freshness outcome in Japanese, and in English as served", () => {
    const served = "the utility has published a year the project has not loaded yet";
    expect(checkText(ja, FRESH, "detail", served)).toBe(rows.ja![key(`${FRESH}, detail, 2`)]);
    expect(checkText(en, FRESH, "detail", served)).toBe(served);
  });

  it("carries the served figures into the Japanese row, as served", () => {
    const measured = "loaded through FY2024, published through FY2025";
    expect(checkTextRow(rows.en!, FRESH, "measured", measured)).toEqual({
      key: key(`${FRESH}, measured`),
      values: { loaded: "2024", published: "2025" },
    });
    expect(checkText(ja, FRESH, "measured", measured)).toBe(
      fill(rows.ja![key(`${FRESH}, measured`)]!, { loaded: "2024", published: "2025" }),
    );
    expect(checkText(ja, "restore.dump", "detail", "dumped 1,234,567 bytes")).toBe(
      fill(rows.ja![key("restore.dump, detail")]!, { bytes: "1,234,567" }),
    );
    const compared = "12 published, 12 stored; missing 0, differing 1, extra 0";
    expect(checkText(ja, "restore.key_numbers", "detail", compared)).toBe(
      fill(rows.ja![key("restore.key_numbers, detail, compared")]!, {
        published: "12",
        stored: "12",
        missing: "0",
        differing: "1",
        extra: "0",
      }),
    );
    expect(checkText(en, "restore.key_numbers", "detail", compared)).toBe(compared);
  });

  it("draws a year with no record in its own row", () => {
    const noLoaded = "no loaded year on record, published through FY2025";
    expect(checkTextRow(rows.en!, FRESH, "measured", noLoaded)).toEqual({
      key: key(`${FRESH}, measured, no loaded`),
      values: { published: "2025" },
    });
    expect(checkText(ja, FRESH, "measured", noLoaded)).toBe(
      fill(rows.ja![key(`${FRESH}, measured, no loaded`)]!, { published: "2025" }),
    );
    const noPublished = "loaded through FY2024, no published year on record";
    expect(checkText(ja, FRESH, "measured", noPublished)).toBe(
      fill(rows.ja![key(`${FRESH}, measured, no published`)]!, { loaded: "2024" }),
    );
    const neither = "no loaded year and no published year on record";
    expect(checkText(ja, FRESH, "measured", neither)).toBe(rows.ja![key(`${FRESH}, measured, neither`)]);
    expect(checkText(en, FRESH, "measured", neither)).toBe(neither);
  });

  it("picks the row of the check's own shape where one check writes two texts", () => {
    expect(checkTextRow(rows.en!, "restore.key_numbers", "detail", "pub.key_number is empty: not compared")?.key).toBe(
      key("restore.key_numbers, detail, empty"),
    );
  });

  it("shows the text as served where no row gives it: another text, a value that is not a figure, another check or field", () => {
    const stderr = "failed: docker exec -i pgdt_pub psql ...\nERROR: relation does not exist";
    expect(checkText(ja, "restore.stopped", "detail", stderr)).toBe(stderr);
    const unread = "loaded through FYNone, published through FY2025";
    expect(checkText(ja, FRESH, "measured", unread)).toBe(unread);
    expect(checkText(ja, "C31", "detail", "loaded and published agree")).toBe("loaded and published agree");
    expect(checkText(ja, FRESH, "measured", "loaded and published agree")).toBe("loaded and published agree");
    expect(checkText(ja, "restore.dump", "detail", "dumped 12,34 bytes")).toBe("dumped 12,34 bytes");
  });

  it("leaves an empty field empty", () => {
    expect(checkText(ja, FRESH, "detail", null)).toBeUndefined();
    expect(checkText(ja, FRESH, "detail", undefined)).toBeUndefined();
  });
});
