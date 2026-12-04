import { describe, expect, it } from "vitest";
import {
  hasRoomForPointRing,
  hasRoomForRing,
  insetRing,
  markedFill,
  markRings,
  nearestApart,
  POINT_RING_RADIUS,
  RING_FROM_ZOOM,
  RING_INSET,
  RING_MAX_SHARE,
  ringWidth,
  screenSize,
  shorterSide,
  type Bounds,
} from "./markDraw";

describe("how a mark is drawn", () => {
  it("leaves a marked unit's fill as it is and fades an unmarked unit with a value to 35%", () => {
    const f: [number, number, number, number] = [10, 20, 30, 255];
    expect(markedFill(f, { hasValue: true, marked: true })).toEqual(f);
    expect(markedFill(f, { hasValue: true, marked: false })).toEqual([10, 20, 30, 89]);
  });
  it("leaves a unit with no value as it is, marked or not", () => {
    const f: [number, number, number, number] = [200, 205, 215, 60];
    expect(markedFill(f, { hasValue: false, marked: false })).toEqual(f);
  });
  it("gives a ring only where the shorter on-screen side is at least 8 px", () => {
    const box: Bounds = [139, 35, 139.05, 35.05];
    const at = (z: number) => hasRoomForRing(shorterSide(box, z));
    expect(at(5)).toBe(false);
    expect(at(11)).toBe(true);
    expect(shorterSide(box, 11)).toBeGreaterThanOrEqual(8);
    expect(shorterSide(box, 5)).toBeLessThan(8);
  });
  it("never draws a stroke wider than 15% of the shorter side, and 1 px where there is room", () => {
    expect(ringWidth(8)).toBe(1);
    expect(ringWidth(100)).toBe(1);
    expect(ringWidth(4)).toBeCloseTo(4 * RING_MAX_SHARE);
  });
  it("sets the ring in from the outline, toward the box's centre", () => {
    const box: Bounds = [0, 0, 0.1, 0.1];
    const ring = [
      [0, 0],
      [0.1, 0],
      [0.1, 0.1],
      [0, 0.1],
      [0, 0],
    ];
    const out = insetRing(ring, box, 12);
    expect(out[0]![0]).toBeGreaterThan(0);
    expect(out[0]![1]).toBeGreaterThan(0);
    expect(out[2]![0]).toBeLessThan(0.1);
    expect(out[2]![1]).toBeLessThan(0.1);
  });
  it("sets the stroke's outer edge 2 px inside the outline (the centre line 2 px and half the width in)", () => {
    const box: Bounds = [139, 35, 139.1, 35.1];
    const ring = [
      [139, 35],
      [139.1, 35],
      [139.1, 35.1],
      [139, 35.1],
      [139, 35],
    ];
    const zoom = 12;
    const [w, h] = screenSize(box, zoom);
    const out = insetRing(ring, box, zoom);
    const width = ringWidth(Math.min(w, h));
    const px = (deg: number) => (deg * 512 * 2 ** zoom) / 360;
    expect(RING_INSET).toBe(2);
    expect(px(out[0]![0]! - 139)).toBeCloseTo(RING_INSET + width / 2, 3);
    expect(px(139.1 - out[2]![0]!)).toBeCloseTo(RING_INSET + width / 2, 3);
  });
});

describe("the rings a mark draws, by unit", () => {
  // Units of different sizes at zoom 9 (about 728 px per degree of longitude): a square of side d degrees is about 728 * d px wide there.
  const square = (x: number, y: number, d: number) => [
    [x, y],
    [x + d, y],
    [x + d, y + d],
    [x, y + d],
    [x, y],
  ];
  const units = [
    { key: "A/tiny", parts: [square(139, 35, 0.002)] }, // about 1.5 px
    { key: "A/under", parts: [square(139.05, 35, 0.0105)] }, // about 7.6 px, just under the line
    { key: "A/near", parts: [square(139.1, 35, 0.012)] }, // about 8.7 px, just over the line
    { key: "A/mid", parts: [square(139.2, 35, 0.02)] },
    { key: "A/big", parts: [square(139.3, 35, 0.2)] },
    // A unit of two parts: one tiny island and one large part. The whole unit is large, so both parts are drawn and both name the unit.
    { key: "A/islands", parts: [square(140, 35, 0.001), square(140.1, 35.1, 0.1)] },
    { key: "A/none", parts: [] },
  ];
  const zoom = 9;
  const entries = markRings(
    units.map((_, i) => i),
    (i) => units[i]!.parts,
    (i) => units[i]!.key,
    zoom,
  );
  const wholeBox = (parts: number[][][]): [number, number, number, number] => {
    const xs = parts.flatMap((q) => q.map((p) => p[0]!));
    const ys = parts.flatMap((q) => q.map((p) => p[1]!));
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  };

  it("names the unit on every entry, and every named unit has room for a ring on its whole outline", () => {
    expect(entries.length).toBeGreaterThan(0);
    for (const e of entries) {
      const unit = units.find((u) => u.key === e.unit);
      expect(unit, e.unit).toBeDefined();
      expect(hasRoomForRing(shorterSide(wholeBox(unit!.parts), zoom)), e.unit).toBe(true);
    }
  });
  it("measures a ring at the 2 px position: its path box widened by the stroke and twice the inset is the unit's own box, at least 8 px on the shorter side", () => {
    for (const e of entries.filter((e) => e.unit !== "A/islands")) {
      const unit = units.find((u) => u.key === e.unit)!;
      const [uw, uh] = screenSize(wholeBox(unit.parts), zoom);
      const [pw, ph] = screenSize(wholeBox([e.path]), zoom);
      expect(pw + e.width + 2 * RING_INSET, e.unit).toBeCloseTo(uw, 3);
      expect(ph + e.width + 2 * RING_INSET, e.unit).toBeCloseTo(uh, 3);
      expect(Math.min(pw, ph) + e.width + 2 * RING_INSET, e.unit).toBeGreaterThanOrEqual(8);
    }
  });
  it("draws no ring for a unit whose whole outline is under 8 px, and none for a unit with no outline", () => {
    expect(entries.some((e) => e.unit === "A/tiny")).toBe(false);
    expect(entries.some((e) => e.unit === "A/under")).toBe(false);
    expect(entries.some((e) => e.unit === "A/near")).toBe(true);
    expect(entries.some((e) => e.unit === "A/none")).toBe(false);
  });
  it("draws one entry per part of a large unit, however small a part is", () => {
    expect(entries.filter((e) => e.unit === "A/islands")).toHaveLength(2);
    expect(entries.filter((e) => e.unit === "A/big")).toHaveLength(1);
  });
  it("leaves out nothing that has room: every unit with room is among the entries", () => {
    for (const u of units.filter((u) => u.parts.length > 0))
      expect(
        entries.some((e) => e.unit === u.key),
        u.key,
      ).toBe(hasRoomForRing(shorterSide(wholeBox(u.parts), zoom)));
  });
});

describe("no ring at national zoom (docs/design/spec-screening.md)", () => {
  // A unit far wider than 8 px at any zoom the map allows: at national zoom it still gets no ring, and from the national threshold on it does.
  const big = [
    [
      [130, 30],
      [140, 30],
      [140, 40],
      [130, 40],
      [130, 30],
    ],
  ];
  it("keeps the national threshold the e2e of the screen reads by value (e2e/screen.spec.ts)", () => {
    expect(RING_FROM_ZOOM).toBe(6);
  });
  it("draws no ring below the national threshold, however wide the unit, and draws it from there", () => {
    const at = (zoom: number) =>
      markRings(
        [0],
        () => big,
        () => "S",
        zoom,
      );
    expect(at(3)).toEqual([]);
    expect(at(RING_FROM_ZOOM - 0.5)).toEqual([]);
    expect(at(RING_FROM_ZOOM)).toHaveLength(1);
  });
  it("gives a dot no ring at national zoom, and one only where it clears the nearest dot", () => {
    expect(hasRoomForPointRing(Infinity, RING_FROM_ZOOM - 0.5)).toBe(false);
    // At zoom 9 a degree is about 728 px: dots 0.05 degrees apart are about 36 px apart, 0.01 about 7 px.
    expect(hasRoomForPointRing(0.05, 9)).toBe(true);
    expect(hasRoomForPointRing(0.01, 9)).toBe(false);
    expect(hasRoomForPointRing((2 * POINT_RING_RADIUS + 2) / ((512 * 2 ** 9) / 360), 9)).toBe(true);
  });
  it("measures each dot's nearest other dot, stretching latitude by the projection, and none for a unit without a dot", () => {
    const apart = nearestApart([[135, 0], [135.1, 0], undefined, [137, 0]]);
    expect(apart[0]).toBeCloseTo(0.1, 6);
    expect(apart[1]).toBeCloseTo(0.1, 6);
    expect(apart[2]).toBe(Infinity);
    expect(apart[3]).toBeCloseTo(1.9, 6);
    // At 60 degrees north a degree of latitude spans about twice the pixels of a degree of longitude.
    const north = nearestApart([
      [137, 60],
      [137, 60.01],
    ]);
    expect(north[0]).toBeCloseTo(0.02, 3);
    expect(nearestApart([[137, 35]])[0]).toBe(Infinity);
  });
});
