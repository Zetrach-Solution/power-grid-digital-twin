import { describe, expect, it } from "vitest";
import { generate, type PolygonMode } from "../../scripts/scale/gen";
import { checkSimplification, checkTopology } from "./topology";

const rings = (mode: PolygonMode) => generate(300, mode).rings.map((r) => r[0]!);

describe("the topology check", () => {
  it("accepts two squares that share an edge", () => {
    const a = [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
      [0, 0],
    ];
    const b = [
      [1, 0],
      [2, 0],
      [2, 1],
      [1, 1],
      [1, 0],
    ];
    expect(checkTopology([a, b])).toMatchObject({ ok: true, outerLoops: 1 });
  });
  it("finds a gap between two squares whose shared edge no longer matches", () => {
    const a = [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
      [0, 0],
    ];
    const b = [
      [1, 0],
      [2, 0],
      [2, 1],
      [1, 1],
      [1, 0],
    ];
    const moved = [
      [1.1, 0],
      [2, 0],
      [2, 1],
      [1.1, 1],
      [1.1, 0],
    ];
    expect(checkSimplification([a, b], [a, b]).ok).toBe(true);
    expect(checkSimplification([a, b], [a, moved]).ok).toBe(false);
  });
  it("finds an overlap: the same polygon twice", () => {
    const a = [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
      [0, 0],
    ];
    expect(checkTopology([a, a])).toMatchObject({ ok: false });
    expect(checkTopology([a, a]).overlapEdges).toBeGreaterThan(0);
  });
  it("finds a hole inside a set", () => {
    // A ring of eight squares around an empty centre.
    const sq = (x: number, y: number) => [
      [x, y],
      [x + 1, y],
      [x + 1, y + 1],
      [x, y + 1],
      [x, y],
    ];
    const cells = [0, 1, 2]
      .flatMap((x) => [0, 1, 2].map((y) => [x, y] as const))
      .filter(([x, y]) => !(x === 1 && y === 1));
    const report = checkTopology(cells.map(([x, y]) => sq(x, y)));
    expect(report.holes).toBe(1);
    expect(report.ok).toBe(false);
  });
});

describe("simplified geometry keeps its neighbours' shared edges", () => {
  for (const mode of ["snapped", "simple"] as PolygonMode[])
    it(`${mode}: no gaps and no overlaps, and as stitched together as the original`, () => {
      expect(checkSimplification(rings("raw"), rings(mode))).toMatchObject({
        ok: true,
        overlapEdges: 0,
        openChains: 0,
        holes: 0,
      });
    });
  it("simplifying each polygon on its own is caught", () => {
    const report = checkSimplification(rings("raw"), rings("naive"));
    expect(report.ok).toBe(false);
    expect(report.outerLoops).toBeGreaterThan(report.originalOuterLoops);
  });
});
