import { generate, type PolygonMode } from "./gen";

// Prints the vertices per polygon of each geometry mode, to compare with the real counts (min 4, p50 8, p90 89, p95 395, p99 2717, max 23561, total 699038 raw;
// min 4, p50 8, p90 29, p95 52, p99 158, max 1019, total 94222 after the snap).
const q = (v: number[], p: number) => v[Math.min(v.length - 1, Math.floor(v.length * p))];
for (const m of ["raw", "snapped", "simple", "naive"] as PolygonMode[]) {
  const d = generate(5881, m);
  const v = [...d.vertexCounts].sort((a, b) => a - b);
  const total = v.reduce((s, x) => s + x, 0);
  console.log(
    m.padEnd(8),
    "total",
    String(total).padStart(8),
    "min",
    v[0],
    "p50",
    q(v, 0.5),
    "p90",
    q(v, 0.9),
    "p95",
    q(v, 0.95),
    "p99",
    q(v, 0.99),
    "max",
    v[v.length - 1],
  );
}
