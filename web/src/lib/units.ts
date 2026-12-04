import type { Lang } from "@/data/types";
import { nf } from "@/lib/time";

/** The unit of every power value on the site: written here once, so a figure and its unit are formatted the same wherever they stand (the ramp's end, the card, the peek bar, a chart's axis). */
export const MW = "MW";

/** A power value with its unit, in the page's language: "19.8 MW". */
export const withMW = (v: number, lang: Lang, digits = 1): string => `${nf(v, lang, digits)} ${MW}`;
