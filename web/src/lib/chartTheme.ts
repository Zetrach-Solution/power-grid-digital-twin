/** A design token (a colour stored as the three numbers of an HSL triple, "34 100% 40%") as the rgba() string a canvas or an SVG renderer reads, resolved where the chart stands, so the theme on screen is the one drawn. */
export function tokenColour(host: Element, name: string, alpha = 1): string {
  const raw = getComputedStyle(host).getPropertyValue(name).trim();
  const m = /^([\d.]+)(?:deg)?\s+([\d.]+)%\s+([\d.]+)%$/.exec(raw);
  if (!m) return `rgba(128,128,128,${alpha})`;
  const h = Number(m[1]) / 360;
  const s = Number(m[2]) / 100;
  const l = Number(m[3]) / 100;
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const channel = (t: number) => {
    const u = ((t % 1) + 1) % 1;
    const v = u < 1 / 6 ? p + (q - p) * 6 * u : u < 1 / 2 ? q : u < 2 / 3 ? p + (q - p) * (2 / 3 - u) * 6 : p;
    return Math.round(v * 255);
  };
  return `rgba(${channel(h + 1 / 3)},${channel(h)},${channel(h - 1 / 3)},${alpha})`;
}

/** The colours a chart uses, taken from the tokens in the theme on screen. */
export interface ChartColours {
  ink: string;
  mute: string;
  line: string;
  accent: string;
  accentWash: string;
  muteSoft: string;
  /** The colour of each variable of the station charts. */
  net: string;
  pv: string;
  demand: string;
}

export function chartColours(host: Element): ChartColours {
  return {
    ink: tokenColour(host, "--ink"),
    mute: tokenColour(host, "--mute"),
    line: tokenColour(host, "--line"),
    accent: tokenColour(host, "--accent"),
    accentWash: tokenColour(host, "--accent", 0.18),
    muteSoft: tokenColour(host, "--mute", 0.6),
    net: tokenColour(host, "--var-net"),
    pv: tokenColour(host, "--var-pv"),
    demand: tokenColour(host, "--var-demand"),
  };
}
