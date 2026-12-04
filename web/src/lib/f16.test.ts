import { describe, expect, it } from "vitest";
import { decodeF16, f16 } from "./f16";

describe("f16", () => {
  it("decodes the values the format is known by", () => {
    expect(f16(0x0000)).toBe(0);
    expect(f16(0x3c00)).toBe(1);
    expect(f16(0xc000)).toBe(-2);
    expect(f16(0x7bff)).toBe(65504);
    expect(f16(0x0001)).toBe(2 ** -24);
  });
  it("keeps infinity and NaN apart", () => {
    expect(f16(0x7c00)).toBe(Infinity);
    expect(f16(0xfc00)).toBe(-Infinity);
    expect(Number.isNaN(f16(0x7e00))).toBe(true);
  });
  it("decodes a run of little-endian values", () => {
    const bytes = new Uint8Array([0x00, 0x3c, 0x00, 0xc0]);
    expect(Array.from(decodeF16(bytes.buffer))).toEqual([1, -2]);
  });
});
