import type { Lang } from "@/data/types";
import { nf } from "@/lib/time";

/**
 * The figures of the Method page's trust section, read from the key numbers and written as the language writes numbers. Each slot is a published row
 * (`stations.headline`, `tiers.register.total.*`, `capture_fy2024.within_10pct`, `regions`, `capture.tolerance_*_pct`); one that the build has not published is
 * undefined, and the row that needs it is not drawn. No figure is typed here. The tolerance band is stored as 90.0 and 110.0 and is written 90 and 110.
 */
export interface TrustFigures {
  headline?: string;
  compared?: string;
  areaTotal?: string;
  notValidated?: string;
  noTier?: string;
  within?: string;
  areas?: string;
  lower?: string;
  upper?: string;
}

const at = (root: unknown, path: string[]): number | undefined => {
  let v = root;
  for (const k of path) v = (v as Record<string, unknown> | undefined)?.[k];
  return typeof v === "number" && Number.isFinite(v) ? v : undefined;
};

export function trustFigures(keyNumbers: unknown, lang: Lang): TrustFigures {
  const f = (path: string[]) => {
    const v = at(keyNumbers, path);
    return v === undefined ? undefined : nf(v, lang, 1);
  };
  return {
    headline: f(["stations", "headline"]),
    compared: f(["tiers", "register", "total", "T1"]),
    areaTotal: f(["tiers", "register", "total", "T2"]),
    notValidated: f(["tiers", "register", "total", "T3"]),
    noTier: f(["tiers", "register", "total", "none"]),
    within: f(["capture_fy2024", "within_10pct"]),
    areas: f(["regions"]),
    lower: f(["capture", "tolerance_lower_pct"]),
    upper: f(["capture", "tolerance_upper_pct"]),
  };
}

/** One row of the trust section: its key and the figures that fill its slots. */
export interface TrustRow {
  key: string;
  vars?: Record<string, string | undefined>;
}

/**
 * The trust section's rows, in the Method page's order, with their slots filled. The Method page and Monitoring's How to read both draw them from here, so the two never read
 * differently; a row whose figure is undefined is left out by the page that draws it.
 */
export function trustRows(trust: TrustFigures): TrustRow[] {
  return [
    {
      key: "Method, trust, tiers",
      vars: {
        headline: trust.headline,
        compared: trust.compared,
        areaTotal: trust.areaTotal,
        notValidated: trust.notValidated,
        noTier: trust.noTier,
      },
    },
    { key: "Method, trust, calibration area" },
    {
      key: "Method, trust, area totals",
      vars: { within: trust.within, areas: trust.areas, lower: trust.lower, upper: trust.upper },
    },
    { key: "Method, trust, not claimed" },
    { key: "Method, trust, held back" },
  ];
}
