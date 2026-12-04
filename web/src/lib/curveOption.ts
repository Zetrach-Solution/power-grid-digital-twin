import type { EChartsCoreOption } from "echarts/core";
import type { ChartColours } from "@/lib/chartTheme";

/** The room, in pixels, between the box of a curve chart and its plot: value labels at the left, hour or axis labels below (more where a line names what the axis counts), the unit above. */
export const CURVE_PLOT = { left: 40, right: 16, top: 16, bottom: 20, bottomWithUnit: 36 } as const;

/** The room between the box and the plot for this chart: none for a bare line (`bare`), which fills its box; otherwise `CURVE_PLOT`, with more below where a line names the axis. */
export function curveInset({ bare, xUnit }: Pick<CurveInput, "bare" | "xUnit">) {
  if (bare) return { left: 0, right: 0, top: 0, bottom: 0 };
  return {
    left: CURVE_PLOT.left,
    right: CURVE_PLOT.right,
    top: CURVE_PLOT.top,
    bottom: xUnit ? CURVE_PLOT.bottomWithUnit : CURVE_PLOT.bottom,
  };
}

export interface CurveLine {
  /** One value per position along the horizontal axis; a position with no value (NaN) breaks the line, never drawn as zero. */
  values: number[];
  colour: "accent" | "ink" | "line";
  /** A design token in place of `colour`, such as `--series-5`: a selected station's own colour (the time dock's derived views), resolved where the chart stands (`resolve`). */
  token?: string;
  /** Below 1 the line is dimmed (a station that is not the highlighted one). */
  opacity?: number;
  width: number;
  /** A dash pattern in pixels (6 on, 4 off), or none for a solid line. */
  dash?: [number, number];
}

/** A band between two values at every position (the daily profile's 10th to 90th percentile), drawn under the lines in a wash. */
export interface CurveBand {
  lo: number[];
  hi: number[];
  /** The design token of the wash, drawn at the band's alpha. */
  token: string;
}

/** A point on the plot at a position along the horizontal axis (0 to 1) and a value: the duration curve's 90-percent and median points. */
export interface CurvePoint {
  at: number;
  value: number;
  /** Filled in ink, or a ring of ink on the surface colour. */
  filled: boolean;
  /** The outer diameter in pixels, the ring included. */
  size: number;
}

/** The width in pixels of a point's ring of ink. */
const RING = 1.5;

export interface CurveInput {
  lines: CurveLine[];
  /** Points drawn over the lines, in the chart (a scatter series), never over it. */
  marks?: CurvePoint[];
  /** The vertical range the plot covers; positions of overlays are read from the same numbers. */
  range: [number, number];
  /** The values whose labels are drawn at the left, and how each is written. */
  yTicks: number[];
  yFormat: (v: number) => string;
  /** The label under a position along the horizontal axis (the index in `lines[].values`), where it has one. */
  xLabels: Map<number, string>;
  /** Gridlines drawn across the plot (those of the build), in the unit of the values. */
  gridlines?: number[];
  band?: CurveBand;
  /** A design token as the renderer reads it, at an alpha: the chart's box resolves the tokens of the lines and the band. */
  resolve?: (token: string, alpha?: number) => string;
  unit: string;
  /** Whether a line under the hour labels names what the horizontal axis counts (the component writes it): the plot leaves room for it. */
  xUnit?: string;
  /** A bare line along a track (the time dock's year track): no unit, no labels and no zero line, the plot fills the box, and each value stands at the middle of its position's
   *  span, as a day stands at the middle of its 24 hours on the track. */
  bare?: boolean;
  colours: ChartColours;
}

/**
 * A curve chart as a chart option: lines over a numbered axis, a faint dotted zero line, optional gridlines, labels at chosen positions, points over the lines, and the unit at the top left. The
 * same builder draws the duration curves (Zetrach-Solution/power-grid-dt-history#1513), and, bare, the line of the year track. A pure function, so it is read in a test without the chart library.
 */
export function curveOption(input: CurveInput): EChartsCoreOption {
  const {
    lines,
    marks = [],
    range,
    yTicks,
    yFormat,
    xLabels,
    gridlines = [],
    band,
    resolve,
    unit,
    bare = false,
    colours,
  } = input;
  const n = lines[0]?.values.length ?? 0;
  const positions = Array.from({ length: n }, (_, i) => i);
  const none = { silent: true, symbol: "none", animation: false } as const;
  const flat = (v: number) => positions.map(() => v);
  const value = (v: number | undefined) => (v !== undefined && Number.isFinite(v) ? v : null);
  const inset = curveInset(input);
  return {
    animation: false,
    title: {
      show: !bare,
      text: unit,
      left: 0,
      top: 0,
      padding: 0,
      textStyle: { color: colours.mute, fontSize: 10, fontWeight: "normal" },
    },
    // The plot is exactly this inset: the library must not shrink it to fit the axis name.
    grid: { ...inset, outerBoundsMode: "none" },
    xAxis: {
      type: "category",
      data: positions,
      boundaryGap: bare,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        show: !bare,
        color: colours.mute,
        fontSize: 10,
        interval: (index: number) => xLabels.has(index),
        formatter: (v: string) => xLabels.get(Number(v)) ?? "",
        hideOverlap: false,
      },
    },
    yAxis: {
      type: "value",
      min: range[0],
      max: range[1],
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: { show: !bare, color: colours.mute, fontSize: 10, customValues: yTicks, formatter: yFormat },
    },
    series: [
      ...gridlines
        .filter((g) => g >= range[0] && g <= range[1])
        .map((g) => ({
          ...none,
          id: `grid-${g}`,
          type: "line",
          data: flat(g),
          lineStyle: { color: colours.line, width: 1 },
          z: 0,
        })),
      ...(bare
        ? []
        : [
            {
              ...none,
              id: "zero",
              type: "line",
              data: flat(0),
              lineStyle: { color: colours.muteSoft, width: 0.5, type: [1.2, 1.2] },
              z: 1,
            },
          ]),
      // The band: a transparent base at its lower value and the range stacked on it.
      ...(band
        ? [
            {
              ...none,
              id: "band-base",
              type: "line",
              stack: "band",
              data: band.lo.map(value),
              lineStyle: { opacity: 0 },
              z: 1,
            },
            {
              ...none,
              id: "band",
              type: "line",
              stack: "band",
              data: band.lo.map((lo, i) => {
                const hi = band.hi[i];
                return value(lo) !== null && value(hi) !== null ? hi! - lo : null;
              }),
              lineStyle: { opacity: 0 },
              areaStyle: { color: resolve ? resolve(band.token, 0.25) : colours.accentWash },
              z: 1,
            },
          ]
        : []),
      ...lines.map((l, i) => ({
        ...none,
        id: `line-${i}`,
        type: "line",
        data: l.values.map(value),
        lineStyle: {
          color: l.token && resolve ? resolve(l.token) : colours[l.colour],
          width: l.width,
          type: l.dash ?? "solid",
          opacity: l.opacity ?? 1,
        },
        z: 2,
      })),
      // The points sit on the position nearest their place along the axis; a ring is filled with the surface, so the line under it does not show through. Not clipped: a point at the top of the
      // range is drawn whole.
      ...(marks.length > 0
        ? [
            {
              id: "marks",
              type: "scatter",
              silent: true,
              animation: false,
              clip: false,
              data: marks.map((m) => ({
                value: [Math.round(Math.min(1, Math.max(0, m.at)) * Math.max(0, n - 1)), m.value],
                symbolSize: Math.max(0, m.size - RING),
                itemStyle: {
                  color: m.filled ? colours.ink : resolve ? resolve("--surface") : "rgba(0,0,0,0)",
                  borderColor: colours.ink,
                  borderWidth: RING,
                  // The library draws a scatter point at 0.8 by default; a mark is drawn whole, as the drawing it replaces was.
                  opacity: 1,
                },
              })),
              z: 3,
            },
          ]
        : []),
    ],
  };
}

/** The values of a sorted curve at `count` evenly spaced places (the first and the last included), so a year of hours is drawn as a few hundred points. */
export function sampleCurve(values: ArrayLike<number>, count: number): number[] {
  const last = values.length - 1;
  return Array.from({ length: count }, (_, i) => values[Math.floor((i / (count - 1)) * last)] ?? 0);
}
