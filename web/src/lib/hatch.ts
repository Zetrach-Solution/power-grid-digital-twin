type Ring = number[][];

/**
 * Diagonal hatch lines inside a polygon, as segments. About `lines` lines cross the polygon's extent whatever its size, so a small and a large service
 * area both read as hatched. Each line x + y = c is cut at the polygon's edges and kept between pairs of crossings (even-odd), so concave shapes work.
 */
export function hatchSegments(ring: Ring, lines = 7): [number, number][][] {
  if (ring.length < 4) return [];
  const sums = ring.map(([x, y]) => (x ?? 0) + (y ?? 0));
  const lo = Math.min(...sums);
  const hi = Math.max(...sums);
  if (hi - lo <= 0) return [];
  const out: [number, number][][] = [];
  for (let k = 1; k <= lines; k++) {
    const c = lo + ((hi - lo) * k) / (lines + 1);
    const xs: number[] = [];
    for (let i = 0; i < ring.length - 1; i++) {
      const [x1 = 0, y1 = 0] = ring[i]!;
      const [x2 = 0, y2 = 0] = ring[i + 1]!;
      const a = x1 + y1 - c;
      const b = x2 + y2 - c;
      if ((a < 0 && b >= 0) || (b < 0 && a >= 0)) xs.push(x1 + ((x2 - x1) * a) / (a - b));
    }
    xs.sort((p, q) => p - q);
    for (let i = 0; i + 1 < xs.length; i += 2) {
      out.push([
        [xs[i]!, c - xs[i]!],
        [xs[i + 1]!, c - xs[i + 1]!],
      ]);
    }
  }
  return out;
}
