/** The typed size, in MW, or null where the entry is not a size: the field takes a number above 0 and nothing else. */
export function parseSize(text: string): number | null {
  const t = text.trim().replace(/,/g, "");
  if (!/^\d+(\.\d+)?$/.test(t)) return null;
  const v = Number(t);
  return Number.isFinite(v) && v > 0 ? v : null;
}

export interface SizeMarks {
  /** Per unit in unit order: marked, that is, a value on the side in view that is at least the size. Units outside the selection and units with no value are never marked. */
  flags: boolean[];
  /** How many units in the selection are marked. */
  marked: number;
  /** How many units in the selection have a value on the side in view (the count's denominator). */
  total: number;
}

/**
 * The size mark: a unit is marked where its stored headroom on the side in view (the level reached in at least the build's share of hours) is at least the typed size. It orders nothing
 * and ranks nothing: a flag per unit, in the register's order, and two counts. A unit with no value is in neither number. `inSelection` is the area filter.
 */
export function sizeMarks(
  values: ArrayLike<number> | undefined,
  size: number | null,
  inSelection: (index: number) => boolean,
): SizeMarks {
  const n = values?.length ?? 0;
  const flags = new Array<boolean>(n).fill(false);
  let marked = 0;
  let total = 0;
  if (!values || size === null) {
    for (let i = 0; i < n; i++) if (inSelection(i) && Number.isFinite(values?.[i])) total++;
    return { flags, marked, total };
  }
  for (let i = 0; i < n; i++) {
    const v = values[i]!;
    if (!inSelection(i) || !Number.isFinite(v)) continue;
    total++;
    if (v >= size) {
      flags[i] = true;
      marked++;
    }
  }
  return { flags, marked, total };
}
