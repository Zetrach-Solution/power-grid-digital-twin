import { NATIONAL_BELOW_ZOOM } from "./placeNames";

/**
 * How a mark is drawn (docs/design/spec-shell-control.md, section 5; docs/design/spec-screening.md): the fill of a marked unit is never touched; the units that have a value and are not
 * marked fade to 35% on the ground; a unit with no value keeps its hatch. At national zoom no ring is drawn at all and the fade alone carries the mark, so the rings of thousands of stations
 * never run together. From there on, a thin ring, 1 px in the theme's ink, is drawn 2 px inside a unit's outline (so it reads as a second line beside the border, not as the border) only where its shorter on-screen side is at least 8 px, and is never wider than
 * 15% of that side, so it cannot cover its unit; a station drawn as a dot gets its ring only where the ring clears the nearest other dot.
 */
export const UNMARKED_ALPHA = 0.35;
export const RING_MIN_SIDE = 8;
export const RING_WIDTH = 1;
export const RING_MAX_SHARE = 0.15;
/** The gap in pixels between a unit's outline and the ring's outer edge: a ring flush with the border cannot be told from it at area zoom (docs/design/spec-shell-control.md, section 5). */
export const RING_INSET = 2;
/** Below this zoom the map is the national view (the zoom under which it names the ten utility areas itself): no ring is drawn. */
export const RING_FROM_ZOOM = NATIONAL_BELOW_ZOOM;
/** The radius in pixels of the ring around a marked dot. */
export const POINT_RING_RADIUS = 7;

/** Whether rings are drawn at a zoom: never at national zoom. */
export const ringsAt = (zoom: number): boolean => zoom >= RING_FROM_ZOOM;

/** A unit's bounding box in degrees: west, south, east, north. */
export type Bounds = readonly [number, number, number, number];

/** Pixels per degree of longitude at a zoom of the 512 px tile map. */
const pxPerDegree = (zoom: number) => (512 * 2 ** zoom) / 360;

/** The unit's on-screen width and height in pixels at a zoom (the height is stretched by the projection's 1/cos of the latitude). */
export function screenSize(box: Bounds, zoom: number): [number, number] {
  const k = pxPerDegree(zoom);
  const lat = ((box[1] + box[3]) / 2) * (Math.PI / 180);
  return [(box[2] - box[0]) * k, ((box[3] - box[1]) * k) / Math.cos(lat)];
}

/** The unit's shorter on-screen side in pixels. */
export const shorterSide = (box: Bounds, zoom: number): number => Math.min(...screenSize(box, zoom));

/** Whether a unit of this size gets a ring. */
export const hasRoomForRing = (side: number): boolean => side >= RING_MIN_SIDE;

/** The ring's stroke width for a unit of this size: 1 px, and never more than 15% of the shorter side. */
export const ringWidth = (side: number): number => Math.min(RING_WIDTH, RING_MAX_SHARE * side);

/**
 * The ring's path set in from the unit's outline so that the stroke's outer edge lies 2 px inside it: every vertex moves toward the box's centre by the same number of pixels as the inset
 * and half the width, in degrees of the zoom it is drawn at.
 */
export function insetRing(ring: readonly (readonly number[])[], box: Bounds, zoom: number): number[][] {
  const [w, h] = screenSize(box, zoom);
  const side = Math.min(w, h);
  const set = RING_INSET + ringWidth(side) / 2;
  const sx = w > 0 ? Math.max(0, (w - 2 * set) / w) : 1;
  const sy = h > 0 ? Math.max(0, (h - 2 * set) / h) : 1;
  const cx = (box[0] + box[2]) / 2;
  const cy = (box[1] + box[3]) / 2;
  return ring.map((p) => [cx + (p[0]! - cx) * sx, cy + (p[1]! - cy) * sy]);
}

/** A fill colour as it is drawn while a mark is set: a unit with a value and not marked is faded to 35%; every other unit is drawn as it is with no mark. */
export function markedFill(
  fill: readonly [number, number, number, number],
  state: { hasValue: boolean; marked: boolean },
): [number, number, number, number] {
  return state.hasValue && !state.marked
    ? [fill[0], fill[1], fill[2], Math.round(fill[3] * UNMARKED_ALPHA)]
    : [fill[0], fill[1], fill[2], fill[3]];
}

/** One drawn ring: the path, its stroke width, and the unit (by key) it belongs to, so a measurement reads the unit from the entry and never matches paths to units by geometry. */
export interface RingEntry {
  unit: string;
  path: number[][];
  width: number;
}

/**
 * The rings a mark draws at a zoom: for each marked unit whose whole outline (every part of it) has a shorter on-screen side of at least 8 px, one entry per part, each naming the unit.
 * `outlines` gives a unit's parts (each the outer ring of a polygon), by the unit's index; a unit without an outline has none.
 */
export function markRings(
  marked: readonly number[],
  outlines: (index: number) => readonly (readonly (readonly number[])[])[] | undefined,
  keyOf: (index: number) => string,
  zoom: number,
): RingEntry[] {
  if (!ringsAt(zoom)) return [];
  return marked.flatMap((i) => {
    const parts = outlines(i);
    if (!parts || parts.length === 0) return [];
    const xs = parts.flatMap((q) => q.map((p) => p[0]!));
    const ys = parts.flatMap((q) => q.map((p) => p[1]!));
    const box: Bounds = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    const side = shorterSide(box, zoom);
    if (!hasRoomForRing(side)) return [];
    return parts.map((q) => ({ unit: keyOf(i), path: insetRing(q, box, zoom), width: ringWidth(side) }));
  });
}

/**
 * Each dot's distance to the nearest other dot, in degrees of longitude on the map's own projection (latitude taken to its Mercator y), so at a zoom the
 * pixels are this times the pixels per degree. A unit without a dot has none (Infinity), and so has a dot with no other.
 */
export function nearestApart(positions: readonly (readonly [number, number] | null | undefined)[]): Float64Array {
  const out = new Float64Array(positions.length).fill(Infinity);
  // The map's own (Mercator) y in degrees of longitude, so a distance in it times the pixels per degree is a distance on screen.
  const mercator = (lat: number) => (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
  const at = positions.flatMap((p, i) => (p ? [{ i, x: p[0], y: mercator(p[1]) }] : []));
  // Sorted by x: for each dot only the neighbours closer in x than its best so far are read, in both directions.
  at.sort((a, b) => a.x - b.x || a.i - b.i);
  for (let a = 0; a < at.length; a++) {
    const p = at[a]!;
    let best = Infinity;
    for (let b = a + 1; b < at.length && at[b]!.x - p.x < best; b++)
      best = Math.min(best, Math.hypot(at[b]!.x - p.x, at[b]!.y - p.y));
    for (let b = a - 1; b >= 0 && p.x - at[b]!.x < best; b--)
      best = Math.min(best, Math.hypot(at[b]!.x - p.x, at[b]!.y - p.y));
    out[p.i] = best;
  }
  return out;
}

/** Whether a marked dot gets its ring at a zoom: not at national zoom, and only where the ring clears the nearest other dot (its diameter and a pixel on each side). */
export const hasRoomForPointRing = (apart: number, zoom: number): boolean =>
  ringsAt(zoom) && apart * pxPerDegree(zoom) >= 2 * POINT_RING_RADIUS + 2;
