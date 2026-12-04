/** Decode one IEEE 754 half-precision value held in a 16-bit unsigned integer. */
export function f16(u: number): number {
  const sign = u & 0x8000 ? -1 : 1;
  const exp = (u >> 10) & 0x1f;
  const frac = u & 0x3ff;
  if (exp === 0) return sign * frac * 2 ** -24;
  if (exp === 31) return frac ? NaN : sign * Infinity;
  return sign * (1 + frac / 1024) * 2 ** (exp - 15);
}

/** Decode a little-endian float16 byte run, as the API serves it on request. */
export function decodeF16(buffer: ArrayBuffer): Float32Array {
  const u = new Uint16Array(buffer);
  const out = new Float32Array(u.length);
  for (let i = 0; i < u.length; i++) out[i] = f16(u[i] ?? 0);
  return out;
}
