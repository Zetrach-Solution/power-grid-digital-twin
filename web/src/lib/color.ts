export type Rgba = [number, number, number, number];

// The look's diverging pair and zero colour (tokens --neg, --pos, --mid), as RGB for the GPU layer.
const NEG = [44, 111, 214] as const;
const POS = [212, 72, 59] as const;
const MID = [246, 246, 246] as const;

/** Net flow to colour: blue below zero, the zero colour at zero, red above, capped symmetrically at `cap`. The cap comes from the data side. */
export function ramp(value: number, cap: number): Rgba {
  const t = Math.max(-1, Math.min(1, value / cap));
  const to = t < 0 ? NEG : POS;
  const w = Math.abs(t);
  const mix = (i: 0 | 1 | 2) => Math.round(MID[i] + (to[i] - MID[i]) * w);
  return [mix(0), mix(1), mix(2), 235];
}

// A one-hue ramp from the pale surface to the accent (tokens --surface-2 and --accent), for a quantity that only grows, such as headroom.
const SEQ_LOW = [238, 241, 245] as const;
const SEQ_HIGH = [29, 95, 196] as const;

/** Headroom to colour: pale at zero, the accent at `scale` and above. Zero is a colour; a missing value is drawn hatched, never by this function. */
export function sequential(value: number, scale: number): Rgba {
  const t = Math.max(0, Math.min(1, value / scale));
  const mix = (i: 0 | 1 | 2) => Math.round(SEQ_LOW[i] + (SEQ_HIGH[i] - SEQ_LOW[i]) * t);
  return [mix(0), mix(1), mix(2), 235];
}

export type Rgb = [number, number, number];

const toLinear = (c: number) => (c / 255 <= 0.04045 ? c / 255 / 12.92 : ((c / 255 + 0.055) / 1.055) ** 2.4);
const fromLinear = (x: number) =>
  Math.round(255 * Math.max(0, Math.min(1, x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055)));
/** sRGB to OKLab and back (Ottosson's matrices): a ramp between two colours is blended here so that the middle of it is not muddier or paler than its ends. */
const toOklab = ([r, g, b]: Rgb): Rgb => {
  const R = toLinear(r);
  const G = toLinear(g);
  const B = toLinear(b);
  const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
  const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
  const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
};
const fromOklab = ([L, a, b]: Rgb): Rgb => {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    fromLinear(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    fromLinear(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    fromLinear(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
  ];
};

/** The net-flow ramp over the theme's own tokens (--neg, --mid, --pos): below zero toward the negative end, above toward the positive end, through the zero colour, blended in OKLab. */
export function divergingOver(neg: Rgb, mid: Rgb, pos: Rgb): (value: number, cap: number) => Rgba {
  const N = toOklab(neg);
  const M = toOklab(mid);
  const P = toOklab(pos);
  return (value, cap) => {
    const t = Math.max(-1, Math.min(1, value / cap));
    const to = t < 0 ? N : P;
    const w = Math.abs(t);
    const [r, g, b] = fromOklab([0, 1, 2].map((k) => M[k]! + (to[k]! - M[k]!) * w) as Rgb);
    return [r, g, b, 235];
  };
}

/**
 * The ramp of the station dots: the colour steps are finer near zero. t = sqrt(|value| / cap), the sign picks the end, and the colour is blended in OKLab from the zero colour toward that end
 * by t. A station at 25% of the cap lands halfway along the ramp. The legend draws the same ramp over a bar laid out in t, so the bar is a plain gradient and its ticks sit at true values.
 */
export function dotRamp(neg: Rgb, mid: Rgb, pos: Rgb): (value: number, cap: number) => Rgba {
  const N = toOklab(neg);
  const M = toOklab(mid);
  const P = toOklab(pos);
  return (value, cap) => {
    const t = Math.sqrt(Math.min(1, Math.abs(value) / cap));
    const to = value < 0 ? N : P;
    const [r, g, b] = fromOklab([0, 1, 2].map((k) => M[k]! + (to[k]! - M[k]!) * t) as Rgb);
    return [r, g, b, 255];
  };
}

/** The three diverging tokens as RGB as seen from `from`, or null where the look does not define them. */
export function readDivergingStops(from: Element | null): { neg: Rgb; mid: Rgb; pos: Rgb; dotMid: Rgb } | null {
  if (!from || typeof getComputedStyle === "undefined") return null;
  try {
    const cs = getComputedStyle(from);
    const neg = hslTripletToRgb(cs.getPropertyValue("--neg"));
    const mid = hslTripletToRgb(cs.getPropertyValue("--mid"));
    const pos = hslTripletToRgb(cs.getPropertyValue("--pos"));
    const dotMid = hslTripletToRgb(cs.getPropertyValue("--dot-mid"));
    return neg && mid && pos && dotMid ? { neg, mid, pos, dotMid } : null;
  } catch {
    return null;
  }
}

/**
 * The net-flow map's colour for a value, as the map draws it from `from` (Zetrach-Solution/power-grid-dt-history#1805): the station dots' ramp (square root, through the visible zero colour) where the map draws dots, else the
 * service-area wash, over the theme's tokens in the dark theme and the older ramp in the light one. One function for the map and every view drawn on the map's scale (the dock's heat map), so
 * the two never differ.
 */
export function mapRamp(from: Element | null, dots: boolean): (value: number, cap: number) => Rgba {
  const stops = readDivergingStops(from);
  if (dots && stops) return dotRamp(stops.neg, stops.dotMid, stops.pos);
  const themed = from ? (from.closest<HTMLElement>("[data-theme]") ?? from.ownerDocument.documentElement) : null;
  const dark = themed?.dataset.theme === "dark";
  return dark && stops ? divergingOver(stops.neg, stops.mid, stops.pos) : ramp;
}

/** An `H S% L%` token value as RGB, or null where it is not that shape. */
export function hslTripletToRgb(raw: string): Rgb | null {
  const m = /^(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?)%$/.exec(raw.trim());
  if (!m) return null;
  const h = Number(m[1]) / 360;
  const sat = Number(m[2]) / 100;
  const l = Number(m[3]) / 100;
  const q = l < 0.5 ? l * (1 + sat) : l + sat - l * sat;
  const p = 2 * l - q;
  const f = (t: number) => {
    const x = (t + 1) % 1;
    const v = x < 1 / 6 ? p + (q - p) * 6 * x : x < 1 / 2 ? q : x < 2 / 3 ? p + (q - p) * (2 / 3 - x) * 6 : p;
    return Math.round(v * 255);
  };
  return [f(h + 1 / 3), f(h), f(h - 1 / 3)];
}

/** The look's five sequential stops (tokens --seq-0 to --seq-4) as seen from `from`, or null where the look does not define them (the older pages keep the two-colour ramp). */
export function readSeqStops(from: Element | null): Rgb[] | null {
  if (!from || typeof getComputedStyle === "undefined") return null;
  try {
    const cs = getComputedStyle(from);
    const stops = [0, 1, 2, 3, 4].map((i) => hslTripletToRgb(cs.getPropertyValue(`--seq-${i}`)));
    return stops.every((x): x is Rgb => x !== null) ? stops : null;
  } catch {
    return null;
  }
}

/** The headroom ramp over `stops` (evenly spaced), so that the map and its legend are drawn from the same colours. */
export function sequentialOver(stops: Rgb[]): (value: number, scale: number) => Rgba {
  return (value, scale) => {
    const t = Math.max(0, Math.min(1, value / scale)) * (stops.length - 1);
    const i = Math.min(stops.length - 2, Math.floor(t));
    const w = t - i;
    const mix = (k: 0 | 1 | 2) => Math.round(stops[i]![k] + (stops[i + 1]![k] - stops[i]![k]) * w);
    return [mix(0), mix(1), mix(2), 235];
  };
}

/** A CSS gradient over the same stops, left to right. */
export const gradientOver = (stops: Rgb[]) =>
  `linear-gradient(to right, ${stops.map((c) => `rgb(${c.join(",")})`).join(", ")})`;
