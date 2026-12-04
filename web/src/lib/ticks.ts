/** Round tick values inside [min, max]: a step of 1, 2 or 5 times a power of ten, giving about `count` intervals. Empty when the range is empty. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  if (!(max > min)) return [];
  const raw = (max - min) / count;
  const base = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * base).find((s) => s >= raw) ?? raw;
  const out: number[] = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step)
    out.push(Math.round(v / step) * step + 0);
  return out;
}

/** The round ticks, plus the range's own ends where no tick is near them, so the lowest trough and the highest peak of a chart are read as values. */
export function labelledTicks(min: number, max: number, count = 4): number[] {
  const ticks = niceTicks(min, max, count);
  const room = (max - min) * 0.15;
  // A range with no extent has one end, not two at the same place.
  const ends = (min === max ? [min] : [min, max]).filter((e) => ticks.every((t) => Math.abs(t - e) > room));
  return [...ticks, ...ends].sort((a, b) => a - b);
}
