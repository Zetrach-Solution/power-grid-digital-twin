import { describe, expect, it } from "vitest";
import { parseSize, sizeMarks } from "./sizeMark";

describe("the typed size", () => {
  it("is a number above 0, and nothing else", () => {
    expect(parseSize("5")).toBe(5);
    expect(parseSize(" 12.5 ")).toBe(12.5);
    expect(parseSize("1,000")).toBe(1000);
    for (const bad of ["", "0", "-3", "abc", "5MW", "1e3", "NaN", "Infinity"]) expect(parseSize(bad), bad).toBeNull();
  });
});

describe("the size mark", () => {
  const values = Float32Array.from([10, 3, Number.NaN, 7, 7, 20]);
  const all = () => true;
  it("marks the units whose value is at least the size, and counts the units with a value as the denominator", () => {
    const m = sizeMarks(values, 7, all);
    expect(m.flags).toEqual([true, false, false, true, true, true]);
    expect(m.marked).toBe(4);
    expect(m.total).toBe(5);
  });
  it("marks nothing until a size is typed, and still counts the denominator", () => {
    const m = sizeMarks(values, null, all);
    expect(m.flags.some(Boolean)).toBe(false);
    expect(m.marked).toBe(0);
    expect(m.total).toBe(5);
  });
  it("leaves units outside the selection out of both numbers, and a unit with no value is never marked", () => {
    const m = sizeMarks(values, 7, (i) => i < 3);
    expect(m.flags).toEqual([true, false, false, false, false, false]);
    expect(m.marked).toBe(1);
    expect(m.total).toBe(2);
  });
  it("orders nothing: the flags stay in the register's order whatever the values", () => {
    expect(sizeMarks(Float32Array.from([1, 9, 5]), 4, all).flags).toEqual([false, true, true]);
  });
});
