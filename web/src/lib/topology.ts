// A check that a set of polygons that should tile an area has no gaps and no overlaps along their shared edges, which is what a simplification that
// treats each polygon on its own breaks and one that simplifies each shared edge once keeps.
//
// Every polygon's outer ring is read counter-clockwise. Along an edge two neighbours share, one polygon runs it one way and the other runs it the other
// way. So: an edge run twice in the same direction is an overlap; an edge with no partner is on the boundary of the whole set or on the boundary of a
// hole. Chaining the unpaired edges gives closed loops: a counter-clockwise loop is the outer boundary (a coast or a border), a clockwise loop is a
// hole in the set, and a chain that does not close means neighbours no longer share their vertices (a sliver or a gap along that edge).

export interface TopologyReport {
  /** Directed edges that more than one polygon runs the same way. */
  overlapEdges: number;
  /** Chains of unpaired edges that do not close. */
  openChains: number;
  /** Closed loops of unpaired edges that run clockwise: holes inside the set. */
  holes: number;
  /** Closed loops that run counter-clockwise: the outer boundary of the set. */
  outerLoops: number;
  /** The share of all edges that a neighbour runs the other way: how much of the set is stitched together. */
  pairedShare: number;
  ok: boolean;
}

type Ring = number[][];

const pt = (p: number[]) => `${p[0]},${p[1]}`;

export function checkTopology(outerRings: Ring[]): TopologyReport {
  const directed = new Map<string, number>();
  const edges: [number[], number[]][] = [];
  for (const ring of outerRings)
    for (let i = 0; i + 1 < ring.length; i++) {
      const a = ring[i]!;
      const b = ring[i + 1]!;
      if (a[0] === b[0] && a[1] === b[1]) continue;
      const k = `${pt(a)}>${pt(b)}`;
      directed.set(k, (directed.get(k) ?? 0) + 1);
      edges.push([a, b]);
    }
  let overlapEdges = 0;
  for (const n of directed.values()) if (n > 1) overlapEdges += n - 1;

  const unpaired = edges.filter(([a, b]) => !directed.has(`${pt(b)}>${pt(a)}`));
  const from = new Map<string, number[]>();
  unpaired.forEach(([a], i) => {
    const k = pt(a);
    const list = from.get(k);
    if (list) list.push(i);
    else from.set(k, [i]);
  });
  const used = new Set<number>();
  let openChains = 0;
  let holes = 0;
  let outerLoops = 0;
  for (let i = 0; i < unpaired.length; i++) {
    if (used.has(i)) continue;
    const start = unpaired[i]![0];
    let at = i;
    let area = 0;
    let closed = false;
    for (;;) {
      used.add(at);
      const [a, b] = unpaired[at]!;
      area += a[0]! * b[1]! - b[0]! * a[1]!;
      if (pt(b) === pt(start)) {
        closed = true;
        break;
      }
      const next = (from.get(pt(b)) ?? []).find((j) => !used.has(j));
      if (next === undefined) break;
      at = next;
    }
    if (!closed) openChains++;
    else if (area < 0) holes++;
    else outerLoops++;
  }
  const pairedShare = edges.length === 0 ? 1 : 1 - unpaired.length / edges.length;
  return {
    overlapEdges,
    openChains,
    holes,
    outerLoops,
    pairedShare,
    ok: overlapEdges === 0 && openChains === 0 && holes === 0,
  };
}

/**
 * Checks a simplified set against the set it was made from. Besides the checks above, the simplified set must not have more separate outer loops than
 * the original: simplifying each polygon on its own leaves every polygon a closed loop of its own, which the loop checks alone cannot tell from a set of
 * islands, and which shows as many more outer loops than the original had. (The share of paired edges is not a safe test: simplification changes it
 * legitimately, because it thins interior and boundary chains by different amounts.)
 */
export function checkSimplification(
  original: Ring[],
  simplified: Ring[],
): TopologyReport & { originalOuterLoops: number } {
  const before = checkTopology(original);
  const after = checkTopology(simplified);
  const kept = after.outerLoops <= before.outerLoops;
  return { ...after, originalOuterLoops: before.outerLoops, ok: after.ok && kept };
}
