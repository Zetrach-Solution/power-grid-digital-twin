/**
 * The accuracy panel's figures, read from the published key numbers (`validation_panel`, the Validator's figures as the member role may read them). Nothing is typed and nothing
 * is computed beyond sums of published per-area counts: a median, a range or a count is the build's. What each cell may say is the Validator's ruling
 * (PGDT_state/validator/accuracy_panel_claims_2026-11-10.md); this file only decides which kind of cell an area has.
 *
 *   scored      n, median r and median CV-RMSE (percent of the mean) are published
 *   count-only  fewer comparisons than `min_for_median`: the count and nothing else (one score would be identifiable by its tier)
 *   none        the area has station-level truth but no comparison of this kind (n is 0)
 *   no-truth    the area has no station-level truth at all (nothing is compared with a station's measurement)
 *
 * The areas come in the order the caller gives, never sorted by a figure.
 */
export type Cell =
  | { kind: "scored"; n: number; r: number; cv: number }
  | { kind: "count-only"; n: number }
  | { kind: "none" }
  | { kind: "no-truth" };

export interface Monthly {
  median: number;
  min: number;
  max: number;
  months: number;
}

export interface AreaRow {
  area: string;
  /** True only for the calibration area: its comparison with measurements is not independent of the calibration. */
  calibration: boolean;
  whole: Cell;
  partial: Cell;
  monthly?: Monthly;
}

export interface Header {
  /** Whole-station comparisons on the register basis, summed from the areas' published counts, the areas they lie in, and how many are in the calibration area. */
  wholeN: number;
  wholeAreas: number;
  wholeInCalibration: number;
  /** Partial comparisons: the sum of the areas' published counts, never added to the whole-station ones. */
  partialN: number;
}

export interface AccuracyPanel {
  areas: AreaRow[];
  minForMedian: number;
  /** The count below which a scored cell is marked a small count: the key's `validation_panel.small_count_below`, or undefined where the build does not publish it (then no mark is drawn). */
  smallBelow?: number;
  header: Header;
}

type Json = Record<string, unknown> | undefined;
const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
const obj = (v: unknown): Json => (v && typeof v === "object" ? (v as Record<string, unknown>) : undefined);

export function accuracyPanel(keyNumbers: unknown, order: string[]): AccuracyPanel | undefined {
  const vp = obj(obj(keyNumbers)?.validation_panel);
  const min = num(vp?.min_for_median);
  const whole = obj(vp?.whole_station);
  if (!vp || min === undefined || !whole) return undefined;
  const truth = obj(vp.station_level_truth);
  const calibration = obj(vp.calibration_area);
  const monthly = obj(vp.monthly_ratio);
  const partial = obj(vp.partial);
  const cell = (block: Json, hasTruth: boolean): Cell => {
    if (!hasTruth) return { kind: "no-truth" };
    const n = num(block?.n);
    if (n === undefined || n === 0) return { kind: "none" };
    const r = num(block?.r_median);
    const cv = num(block?.cv_rmse_median);
    return n >= min && r !== undefined && cv !== undefined ? { kind: "scored", n, r, cv } : { kind: "count-only", n };
  };
  const areas: AreaRow[] = order.map((area) => {
    const m = obj(monthly?.[area]);
    const med = num(m?.median);
    const lo = num(m?.min);
    const hi = num(m?.max);
    const months = num(m?.n_months);
    return {
      area,
      calibration: calibration?.[area] === true,
      whole: cell(obj(whole[area]), truth?.[area] === true),
      partial: cell(obj(partial?.[area]), truth?.[area] === true),
      monthly:
        med !== undefined && lo !== undefined && hi !== undefined && months !== undefined
          ? { median: med, min: lo, max: hi, months }
          : undefined,
    };
  });
  const n = (c: Cell) => (c.kind === "scored" || c.kind === "count-only" ? c.n : 0);
  const header: Header = {
    wholeN: areas.reduce((s, a) => s + n(a.whole), 0),
    wholeAreas: areas.filter((a) => n(a.whole) > 0).length,
    wholeInCalibration: areas.filter((a) => a.calibration).reduce((s, a) => s + n(a.whole), 0),
    partialN: areas.reduce((s, a) => s + n(a.partial), 0),
  };
  return { areas, minForMedian: min, smallBelow: num(vp.small_count_below), header };
}

/** The ten areas north to south, the page's one fixed order (docs/design/spec-accuracy-panel.md): in both languages, whatever the data. An area the list does not know follows, in the build's order. */
export const NORTH_TO_SOUTH = [
  "HOKKAIDO",
  "TOHOKU",
  "TEPCO",
  "CHUBU",
  "HOKURIKU",
  "KANSAI",
  "CHUGOKU",
  "SHIKOKU",
  "KYUSHU",
  "OKINAWA",
];
export const fixedOrder = (buildAreas: string[]): string[] => [
  ...NORTH_TO_SOUTH.filter((a) => buildAreas.includes(a)),
  ...buildAreas.filter((a) => !NORTH_TO_SOUTH.includes(a)),
];

/**
 * One rounding for the whole page: half away from zero on the decimal digits, so a median never prints outside the range it sits in (1.02 beside a range of 0.9 to 1.2 was the first pass).
 * r and the monthly ratio take two decimals, CV-RMSE one; a capture is written with the digits the key holds and never one more.
 */
export const round = (v: number, digits: number): number => {
  const sign = v < 0 ? -1 : 1;
  return sign * Number(Math.round(Number(`${Math.abs(v)}e${digits}`)) + `e-${digits}`);
};
export const decimalsOf = (v: number): number => (String(v).split(".")[1] ?? "").length;
export const DIGITS = { r: 2, ratio: 2, cv: 1 } as const;
