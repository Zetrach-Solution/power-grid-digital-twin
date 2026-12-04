import { expect, it } from "vitest";
import { hatchSegments } from "./hatch";

const square = [
  [0, 0],
  [4, 0],
  [4, 4],
  [0, 4],
  [0, 0],
];

it("draws diagonal lines inside a square, each on x + y = c and inside the square", () => {
  const segs = hatchSegments(square, 5);
  expect(segs.length).toBeGreaterThanOrEqual(5);
  for (const [[x1, y1], [x2, y2]] of segs.map((s) => [s[0]!, s[1]!] as const)) {
    expect(x1 + y1).toBeCloseTo(x2 + y2);
    for (const v of [x1, y1, x2, y2]) {
      expect(v).toBeGreaterThanOrEqual(-1e-9);
      expect(v).toBeLessThanOrEqual(4 + 1e-9);
    }
  }
});

it("cuts a concave shape in pairs, so no line crosses the notch", () => {
  const u = [
    [0, 0],
    [6, 0],
    [6, 6],
    [4, 6],
    [4, 2],
    [2, 2],
    [2, 6],
    [0, 6],
    [0, 0],
  ];
  const segs = hatchSegments(u, 9);
  const inside = (x: number, y: number) => !(x > 2 && x < 4 && y > 2); // the notch
  for (const s of segs) {
    const mx = (s[0]![0] + s[1]![0]) / 2;
    const my = (s[0]![1] + s[1]![1]) / 2;
    expect(inside(mx, my)).toBe(true);
  }
});

it("a small polygon still gets lines", () => {
  const tiny = square.map(([x, y]) => [x! / 1000, y! / 1000]);
  expect(hatchSegments(tiny).length).toBeGreaterThan(0);
});
