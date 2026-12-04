import { describe, expect, it } from "vitest";
import {
  divergingOver,
  dotRamp,
  gradientOver,
  hslTripletToRgb,
  mapRamp,
  ramp,
  sequential,
  sequentialOver,
} from "./color";

describe("ramp", () => {
  it("is the zero colour at zero", () => {
    expect(ramp(0, 10).slice(0, 3)).toEqual([246, 246, 246]);
  });
  it("is blue below zero and red above, and saturates at the cap", () => {
    const low = ramp(-10, 10);
    const high = ramp(10, 10);
    expect(low[2]).toBeGreaterThan(low[0]);
    expect(high[0]).toBeGreaterThan(high[2]);
    expect(ramp(-99, 10)).toEqual(low);
    expect(ramp(99, 10)).toEqual(high);
  });
  it("is symmetric about zero", () => {
    const a = ramp(-5, 10);
    const b = ramp(5, 10);
    expect(a[3]).toBe(b[3]);
  });
});

describe("sequential", () => {
  it("is pale at zero, the accent at the scale, and saturates above it", () => {
    expect(sequential(0, 10).slice(0, 3)).toEqual([238, 241, 245]);
    expect(sequential(10, 10).slice(0, 3)).toEqual([29, 95, 196]);
    expect(sequential(99, 10)).toEqual(sequential(10, 10));
  });
  it("a small positive value differs from zero", () => {
    expect(sequential(0.5, 10)).not.toEqual(sequential(0, 10));
  });
});

describe("the look's sequential stops", () => {
  const stops: [number, number, number][] = [
    [0, 0, 0],
    [100, 100, 100],
    [200, 200, 200],
  ];
  it("run over the stops evenly, and the legend gradient names the same colours", () => {
    const f = sequentialOver(stops);
    expect(f(0, 10).slice(0, 3)).toEqual([0, 0, 0]);
    expect(f(5, 10).slice(0, 3)).toEqual([100, 100, 100]);
    expect(f(99, 10).slice(0, 3)).toEqual([200, 200, 200]);
    expect(gradientOver(stops)).toBe("linear-gradient(to right, rgb(0,0,0), rgb(100,100,100), rgb(200,200,200))");
  });
  it("reads a token triplet as RGB, and nothing else", () => {
    expect(hslTripletToRgb("0 0% 100%")).toEqual([255, 255, 255]);
    expect(hslTripletToRgb("34 100% 40%")).toEqual([204, 116, 0]);
    expect(hslTripletToRgb("blue")).toBeNull();
  });
});

describe("the dark net-flow ramp over the theme's tokens", () => {
  const neg: [number, number, number] = [0x54, 0x97, 0xd9];
  const mid: [number, number, number] = [0x2b, 0x2e, 0x32];
  const pos: [number, number, number] = [0xf0, 0xb0, 0x30];
  const ramp = divergingOver(neg, mid, pos);
  it("is the tokens at the ends and at zero, with no white in between", () => {
    expect(ramp(-5, 5).slice(0, 3)).toEqual(neg);
    expect(ramp(0, 5).slice(0, 3)).toEqual(mid);
    expect(ramp(5, 5).slice(0, 3)).toEqual(pos);
    for (const v of [-2.5, -1, 1, 2.5]) {
      const [r, g, b] = ramp(v, 5);
      expect(Math.min(r, g, b)).toBeLessThan(0xd0);
    }
  });
  it("caps at the scale: a value beyond it is the end colour", () => {
    expect(ramp(50, 5).slice(0, 3)).toEqual(pos);
    expect(ramp(-50, 5).slice(0, 3)).toEqual(neg);
  });
});

describe("the station dots' ramp", () => {
  const neg: [number, number, number] = [0x54, 0x97, 0xd9];
  const mid: [number, number, number] = [0x6d, 0x72, 0x77];
  const pos: [number, number, number] = [0xf0, 0xb0, 0x30];
  const ramp = dotRamp(neg, mid, pos);
  it("is the visible zero colour at zero and the ends at the cap and beyond", () => {
    expect(ramp(0, 29.3).slice(0, 3)).toEqual(mid);
    expect(ramp(29.3, 29.3).slice(0, 3)).toEqual(pos);
    expect(ramp(-29.3, 29.3).slice(0, 3)).toEqual(neg);
    expect(ramp(99, 29.3).slice(0, 3)).toEqual(pos);
  });
  it("is on the square root: a station at 25% of the cap is halfway along the ramp, so small flows pick up colour", () => {
    const quarter = ramp(29.3 / 4, 29.3);
    const half = dotRamp(neg, mid, pos)(29.3 / 4, 29.3);
    expect(quarter).toEqual(half);
    // Halfway in t is the same colour as a linear ramp at 50% of the cap: sqrt(0.25) = 0.5.
    const linearHalf = divergingOver(mid, mid, pos)(0.5 * 29.3, 29.3);
    expect(quarter.slice(0, 3)).toEqual(linearHalf.slice(0, 3));
  });
});

describe("mapRamp", () => {
  it("is the light theme's ramp where no tokens can be read, for the dots and the wash alike", () => {
    expect(mapRamp(null, true)).toBe(ramp);
    expect(mapRamp(null, false)).toBe(ramp);
  });
});
