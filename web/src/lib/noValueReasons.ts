import type { MapCounts } from "@/data/types";

/** Reasons the PM's rows say in the same words are one line with their counts added: neither names a model or a layer, only that the substation has no series of its own. */
const GROUPS = [
  ["no-published-flow"],
  ["negative-demand"],
  ["series-shared", "no-covariates"],
  ["no-capacity"],
] as const;

export interface ReasonLine {
  /** The first code of the group: the copy row's key suffix. */
  code: string;
  n: number;
}

/**
 * The reason lines of a map's no-value count, one per group of reasons with a unit in it, each with its units added. Null unless the lines account for every unit
 * without a value and each has a copy row: a code the page does not know, an unexplained unit or a missing row would leave lines that add up to less than the count,
 * so then only the count is shown.
 */
export function reasonLines(counts: MapCounts, hasRow: (code: string) => boolean): ReasonLine[] | null {
  const lines = GROUPS.flatMap((codes) => {
    const n = codes.reduce((s, c) => s + (counts.byReason[c] ?? 0), 0);
    return n > 0 ? [{ code: codes[0], n }] : [];
  });
  const explained = lines.reduce((s, l) => s + l.n, 0);
  return explained === counts.withoutValue && lines.every((l) => hasRow(l.code)) ? lines : null;
}
