import { hslTripletToRgb, type Rgb, type Rgba } from "./color";
import { hatchStrength } from "./outline";

/** The hatch's full alpha and line width in pixels, as the map draws them (MapView), before `hatchStrength` takes its share. */
export const HATCH_ALPHA = 230 / 255;
export const HATCH_WIDTH_PX = 1.5;
/** Lines across a unit's extent (hatch.ts). */
export const HATCH_LINES = 7;

// What a page outside the Control frame has always drawn: a light fill and a dark slate hatch. The frame's tokens replace both.
const LEGACY_FILL: Rgb = [228, 233, 240];
const LEGACY_HATCH: Rgb = [70, 80, 98];

export interface NoValueColours {
  fill: Rgba;
  hatch: Rgb;
  /** True where the colours are the frame's tokens (the Control look), false for the page's older ones. */
  themed: boolean;
}

/**
 * How much of its full strength the hatch is drawn at, 0 to 1, from the outline's share. In the Control look a tile too small to carry its hatch is drawn as its fill alone (the rule is that
 * a no-value tile is never brighter than the dimmest value tile, and a few pixels of lines over a few pixels of tile would be the hatch's colour, not the fill's); the older look keeps its 40% floor.
 */
export const hatchShare = (themed: boolean, share: number): number => (themed ? share : hatchStrength(share));

/**
 * The colours of a unit with no value (the Designer's rule, tokens.reference.css): the fill is `--no-value` and the hatch is `--mute`, both of the theme on screen, read where the map is.
 * Outside the Control frame, where the tokens are not set, the colours stay the ones the page has always had.
 */
export function noValueColours(from: Element | null): NoValueColours {
  try {
    if (from && typeof getComputedStyle !== "undefined") {
      const cs = getComputedStyle(from);
      const fill = hslTripletToRgb(cs.getPropertyValue("--no-value"));
      const hatch = hslTripletToRgb(cs.getPropertyValue("--mute"));
      if (fill && hatch) return { fill: [...fill, 255], hatch, themed: true };
    }
  } catch {
    /* not in a browser */
  }
  return { fill: [...LEGACY_FILL, 255], hatch: LEGACY_HATCH, themed: false };
}

/** Relative luminance of an sRGB colour, 0 to 1. */
export function luminance([r, g, b]: Rgb): number {
  const lin = (v: number) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

/** WCAG contrast ratio of two sRGB colours, 1 to 21. */
export function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/**
 * The median colour of a no-value tile of `tilePx` pixels a side, hatch included, rendered the way the map draws it: `HATCH_LINES` diagonal lines across the tile's extent, each
 * `HATCH_WIDTH_PX` wide and `HATCH_ALPHA` opaque, both scaled by `hatchShare`, over the fill. Sampled pixel by pixel, so a tile too small to carry its hatch reads as hatch.
 */
export function renderedMedianColour(colours: NoValueColours, tilePx: number, share: number): Rgb {
  const s = hatchShare(colours.themed, share);
  const alpha = HATCH_ALPHA * s;
  const half = (HATCH_WIDTH_PX * s) / 2;
  // x + y = c for c = extent * k / (lines + 1); the perpendicular distance of a pixel centre to a line is |x + y - c| / sqrt(2).
  const step = (2 * tilePx) / (HATCH_LINES + 1);
  const fill: Rgb = [colours.fill[0], colours.fill[1], colours.fill[2]];
  const mixed = colours.hatch.map((h, i) => Math.round(fill[i]! + (h - fill[i]!) * alpha)) as unknown as Rgb;
  const px: Rgb[] = [];
  for (let y = 0; y < tilePx; y++)
    for (let x = 0; x < tilePx; x++) {
      const sum = x + 0.5 + y + 0.5;
      const k = Math.round(sum / step);
      const onLine = k >= 1 && k <= HATCH_LINES && Math.abs(sum - k * step) / Math.SQRT2 <= half;
      px.push(onLine ? mixed : fill);
    }
  px.sort((a, b) => luminance(a) - luminance(b));
  return px[Math.floor(px.length / 2)]!;
}
