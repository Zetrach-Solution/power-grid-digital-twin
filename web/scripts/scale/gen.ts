// Synthetic data at production size, for the scale rehearsal only: 5,968 service-area polygons, 8,760 hours, three series per station.
// Every value is invented by a closed-form rule from the station's index; none is an estimate and none comes from a real station or polygon.

export const HOURS = 8760;
export const AREAS = [
  "AREA_A",
  "AREA_B",
  "AREA_C",
  "AREA_D",
  "AREA_E",
  "AREA_F",
  "AREA_G",
  "AREA_H",
  "AREA_I",
  "AREA_J",
] as const;

/**
 * How the geometry is built. The vertex counts follow the real distribution of the service areas (PGDT_state/operator/voronoi_vertex_counts_out.txt, counts
 * only): a median polygon of 8 vertices and a long tail. raw, snapped and simple simplify each shared edge chain once, so neighbours keep sharing their
 * vertices (what mapshaper or TopoJSON do): raw keeps every vertex, snapped models the page's 0.003 degree snap by its effect on the counts
 * (p90 89 to 29, p99 2,717 to 158), simple caps a chain at 10 vertices. naive thins each polygon on its own, which the topology check must catch; it is never served.
 */
export type PolygonMode = "raw" | "snapped" | "simple" | "naive";

/** Chain length (segments) at a quantile of the chains: calibrated so the polygons come out near the real quantiles. */
const CHAIN_KNOTS: [number, number][] = [
  [0, 1],
  [0.5, 1.4],
  [0.78, 3],
  [0.92, 12],
  [0.97, 70],
  [0.99, 450],
  [0.997, 2600],
  [1, 14000],
];
/** Polygon vertex counts before and after the page's snap at the real quantiles (min, p50, p90, p95, p99, max), for the snapped model. */
const RAW_Q = [4, 8, 89, 395, 2717, 23561];
// Raised from the published quantiles (29, 52, 158, 1019) because the model thins chains, not whole polygons, and so lands below them.
const SNAP_Q = [4, 8, 42, 80, 230, 1500];

function interp(x: number, xs: number[], ys: number[], log = true): number {
  if (x <= xs[0]!) return ys[0]!;
  for (let i = 1; i < xs.length; i++)
    if (x <= xs[i]!) {
      const t = log
        ? (Math.log(x) - Math.log(xs[i - 1]!)) / (Math.log(xs[i]!) - Math.log(xs[i - 1]!))
        : (x - xs[i - 1]!) / (xs[i]! - xs[i - 1]!);
      return log
        ? Math.exp(Math.log(ys[i - 1]!) + t * (Math.log(ys[i]!) - Math.log(ys[i - 1]!)))
        : ys[i - 1]! + t * (ys[i]! - ys[i - 1]!);
    }
  return ys[ys.length - 1]!;
}

type Pt = [number, number];
const DX = 0.155;
const DY = 0.145;
const r5 = (v: number) => Math.round(v * 1e5) / 1e5;
const r4 = (v: number) => Math.round(v * 1e4) / 1e4;

/**
 * A tessellation of a grid of cells whose shared edges are wobbly chains of vertices. Each polygon is four chains, and a chain belongs to two
 * neighbours, so the polygons share every interior edge exactly, as service areas built from one Voronoi diagram do.
 */
function tessellation(mode: PolygonMode) {
  const corner = (c: number, r: number): Pt => [
    130 + c * DX + (hash01(c, r) - 0.5) * 0.12 * DX,
    31 + r * DY + (hash01(r, c + 1000) - 0.5) * 0.12 * DY,
  ];
  const memo = new Map<string, Pt[]>();
  const rawChain = (kind: "h" | "v", c: number, r: number): Pt[] => {
    const a = corner(c, r);
    const b = kind === "h" ? corner(c + 1, r) : corner(c, r + 1);
    const g = rng(c * 7919 + r * 104729 + (kind === "h" ? 1 : 2));
    const u = g();
    const k = Math.max(
      1,
      Math.round(
        interp(
          u,
          CHAIN_KNOTS.map((x) => x[0] + 1e-9),
          CHAIN_KNOTS.map((x) => x[1]),
        ),
      ),
    );
    const phi = g() * 6.28;
    const psi = g() * 6.28;
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const nx = -(b[1] - a[1]) / len;
    const ny = (b[0] - a[0]) / len;
    const amp = 0.12 * (kind === "h" ? DY : DX);
    const pts: Pt[] = [];
    for (let t = 0; t <= k; t++) {
      const s = t / k;
      const off =
        Math.sin(Math.PI * s) *
        (amp * (0.6 * Math.sin(2 * Math.PI * 3 * s + phi) + 0.4 * Math.sin(2 * Math.PI * 7 * s + psi)) +
          0.0015 * (g() - 0.5));
      pts.push([a[0] + (b[0] - a[0]) * s + nx * off, a[1] + (b[1] - a[1]) * s + ny * off]);
    }
    pts[0] = a;
    pts[k] = b;
    return pts;
  };
  const chain = (kind: "h" | "v", c: number, r: number): Pt[] => {
    const key = `${kind}${c},${r}`;
    const hit = memo.get(key);
    if (hit) return hit;
    const raw = rawChain(kind, c, r);
    // The number of segments this mode keeps; the points are taken evenly along the raw chain, once, so both neighbours get the same ones.
    const kept =
      mode === "snapped"
        ? Math.max(1, Math.round(interp(4 * (raw.length - 1), RAW_Q, SNAP_Q) / 4))
        : mode === "simple"
          ? Math.min(raw.length - 1, 10)
          : raw.length - 1;
    const keep = Math.min(kept, raw.length - 1);
    const pts = Array.from({ length: keep + 1 }, (_, j) => raw[Math.round((j * (raw.length - 1)) / keep)]!);
    const round = mode === "raw" || mode === "naive" ? r5 : r4;
    const out: Pt[] = pts.map(([x, y]) => [round(x), round(y)] as Pt);
    memo.set(key, out);
    return out;
  };
  const rev = (a: Pt[]) => [...a].reverse();
  /** The counter-clockwise ring of cell (c, r). */
  const ring = (c: number, r: number): Pt[] => {
    const full = [
      ...chain("h", c, r),
      ...chain("v", c + 1, r).slice(1),
      ...rev(chain("h", c, r + 1)).slice(1),
      ...rev(chain("v", c, r)).slice(1),
    ];
    if (mode !== "naive") return full;
    // Each polygon on its own drops every other vertex (from an offset of its own), so shared edges stop matching.
    if (full.length < 9) return full;
    const off = (c + r) % 2;
    const out = full.filter((_, j) => j % 2 === off || j === 0).map(([x, y]) => [r4(x), r4(y)] as Pt);
    out.push(out[0]!);
    return out;
  };
  return { ring, corner };
}

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const hash01 = (a: number, b: number) => ((Math.imul(a + 1, 2654435761) ^ Math.imul(b + 7, 40503)) >>> 0) / 4294967296;

export interface ScaleUnit {
  key: string;
  name: string;
  area: string;
  municipality: string | null;
  centre: [number, number];
  hasSeries: boolean;
  rankingEligible: boolean;
  loadHeadroomEligible: boolean;
  reverseHeadroomEligible: boolean;
  capacity: number | null;
  layer: "z1" | "z1s" | "z2";
  // Generator parameters, not served.
  demand: number;
  pv: number;
}

export interface ScaleData {
  units: ScaleUnit[];
  /** One polygon per unit: an array of rings, the first the outer ring. */
  rings: number[][][][];
  vertexCounts: number[];
  net(i: number, h: number): number;
  series(i: number): { net: Float32Array; gross: Float32Array; pv: Float32Array };
  areaSum: Record<"net" | "pv" | "demand", Record<string, Float64Array>>;
}

export function generate(n = 5968, mode: PolygonMode = "raw", seed = 1): ScaleData {
  const r = rng(seed);
  const cols = Math.ceil(Math.sqrt(n));
  const tess = tessellation(mode);
  const units: ScaleUnit[] = [];
  const rings: number[][][][] = [];
  const vertexCounts: number[] = [];
  const perArea = Math.ceil(n / AREAS.length);
  for (let i = 0; i < n; i++) {
    const area = AREAS[Math.min(AREAS.length - 1, Math.floor(i / perArea))]!;
    const col = i % cols;
    const row = Math.floor(i / cols);
    const cx = 130 + col * 0.155;
    const cy = 31 + row * 0.145;
    const demand = 2 + r() * 28;
    const pv = r() * 25;
    const hasSeries = i % 53 !== 0;
    const layer = i % 5 === 0 ? "z2" : i % 3 === 0 ? "z1s" : "z1";
    const capacity = i % 41 === 0 ? null : 5 + (demand + pv) * 1.5;
    units.push({
      key: `${area}/S${String(i + 1).padStart(4, "0")}`,
      name: `Substation ${i + 1}`,
      area,
      municipality: i % 7 === 0 ? null : `Town ${(i % 300) + 1}`,
      centre: [Math.round(cx * 1e4) / 1e4, Math.round(cy * 1e4) / 1e4],
      hasSeries,
      rankingEligible: hasSeries && i % 97 !== 0,
      loadHeadroomEligible: capacity !== null && layer === "z1",
      reverseHeadroomEligible: capacity !== null && hasSeries,
      capacity: capacity === null ? null : Math.round(capacity * 10) / 10,
      layer,
      demand,
      pv,
    });
    const ring = tess.ring(col, row);
    rings.push([ring]);
    vertexCounts.push(ring.length);
  }

  const dem = (u: ScaleUnit, i: number, h: number) => {
    const hh = h % 24;
    const day = Math.floor(h / 24);
    return (
      u.demand *
      (0.75 + 0.25 * Math.sin((2 * Math.PI * (hh - 15)) / 24)) *
      (1 + 0.15 * Math.cos((2 * Math.PI * day) / 365)) *
      (1 + 0.02 * (hash01(i, h) - 0.5))
    );
  };
  const pvAt = (u: ScaleUnit, i: number, h: number) => {
    const hh = h % 24;
    const day = Math.floor(h / 24);
    const sun = Math.max(0, Math.sin((Math.PI * (hh - 6)) / 12));
    const season = 0.6 + 0.4 * Math.sin((2 * Math.PI * (day - 80)) / 365);
    return u.pv * sun * season * (0.6 + 0.4 * hash01(i, day));
  };
  const net = (i: number, h: number) => dem(units[i]!, i, h) - pvAt(units[i]!, i, h);
  const series = (i: number) => {
    const o = { net: new Float32Array(HOURS), gross: new Float32Array(HOURS), pv: new Float32Array(HOURS) };
    const u = units[i]!;
    for (let h = 0; h < HOURS; h++) {
      const d = dem(u, i, h);
      const p = pvAt(u, i, h);
      o.gross[h] = d;
      o.pv[h] = p;
      o.net[h] = d - p;
    }
    return o;
  };
  const areaSum = {
    net: {} as Record<string, Float64Array>,
    pv: {} as Record<string, Float64Array>,
    demand: {} as Record<string, Float64Array>,
  };
  for (const a of AREAS) for (const k of ["net", "pv", "demand"] as const) areaSum[k][a] = new Float64Array(HOURS);
  units.forEach((u, i) => {
    if (!u.hasSeries) return;
    for (let h = 0; h < HOURS; h++) {
      const d = dem(u, i, h);
      const p = pvAt(u, i, h);
      areaSum.net[u.area]![h]! += d - p;
      areaSum.pv[u.area]![h]! += p;
      areaSum.demand[u.area]![h]! += d;
    }
  });
  return { units, rings, vertexCounts, net, series, areaSum };
}
