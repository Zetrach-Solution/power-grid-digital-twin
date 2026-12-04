/** For each area, the substations eligible for the side in view and how many of them have a value. On the load side the eligible are those whose level a published flow sets (decision 0038). */
export function headroomByArea(
  units: { area: string }[] | undefined,
  map: { values: ArrayLike<number>; reasons?: (string | null)[] } | null | undefined,
  direction: "reverse" | "load",
) {
  const by = new Map<string, { n: number; m: number }>();
  if (!map || !units) return by;
  // The load side's eligible set is read from the served reasons; without them it is unknown, and nothing is drawn rather than a count over the wrong set.
  if (direction === "load" && !map.reasons) return by;
  units.forEach((u, i) => {
    if (direction === "load" && map.reasons?.[i] === "no-published-flow") return;
    const row = by.get(u.area) ?? { n: 0, m: 0 };
    row.m++;
    if (Number.isFinite(map.values[i] ?? Number.NaN)) row.n++;
    by.set(u.area, row);
  });
  return by;
}
