import type { EChartsCoreOption } from "echarts/core";
import type { Lang } from "@/data/types";
import type { ChartColours } from "@/lib/chartTheme";
import { PLOT } from "@/lib/hourlySeriesOption";
import { labelledTicks } from "@/lib/ticks";
import { nf, windowTicks } from "@/lib/time";
import type { DailyBand } from "@/lib/yearBand";

/** Up to this many hours the dock's chart draws each hour; over it, each day's band (docs/design/spec-time-mode.md item 5: up to 8 days, hours). */
export const HOURLY_UP_TO = 8 * 24;

/** What the dock's chart draws over a window: each hour, or each day's minimum to maximum with the median. */
export const dockMode = (window: readonly [number, number]): "hour" | "band" =>
  window[1] - window[0] + 1 <= HOURLY_UP_TO ? "hour" : "band";

/** One station in the dock's chart: its hourly year, its daily band, and its colour as the renderer reads it. The highlighted one (`strong`) is drawn at full strength with its band. */
export interface DockRow {
  key: string;
  values: ArrayLike<number>;
  band: DailyBand;
  /** The station's colour, and the same at the band's alpha. */
  colour: string;
  wash: string;
  strong: boolean;
}

/** The days a window touches, and where each is drawn: at its middle hour, held inside the window so an end day that is cut is drawn at the window's edge. */
function daysOf(window: readonly [number, number]): { day: number; x: number }[] {
  const [from, to] = window;
  const out: { day: number; x: number }[] = [];
  for (let d = Math.floor(from / 24); d <= Math.floor(to / 24); d++)
    out.push({ day: d, x: Math.min(to, Math.max(from, d * 24 + 12)) });
  return out;
}

const finite = (v: number | undefined): v is number => v !== undefined && Number.isFinite(v);

/** The vertical range over the window: zero and every value drawn (the bands of the strong rows, the medians or the hours of all). */
export function dockRange(rows: DockRow[], window: readonly [number, number]): [number, number] {
  let min = 0;
  let max = 0;
  const take = (v: number | undefined) => {
    if (!finite(v)) return;
    if (v < min) min = v;
    if (v > max) max = v;
  };
  if (dockMode(window) === "hour") for (const r of rows) for (let h = window[0]; h <= window[1]; h++) take(r.values[h]);
  else
    for (const r of rows)
      for (const { day } of daysOf(window)) {
        take(r.band.median[day]);
        if (r.strong) {
          take(r.band.min[day]);
          take(r.band.max[day]);
        }
      }
  return [min, max > min ? max : min + 1];
}

/**
 * The time dock's chart as a chart option (Zetrach-Solution/power-grid-dt-history#1805): the selected stations over the time window, one colour each, on one MW axis with a dashed zero line. Over a window longer than 8 days it draws
 * each day's minimum to maximum as a band (the highlighted station only) and each day's median as a line; up to 8 days it draws each hour. The others are drawn dimmed. The x axis is the hour of
 * the year, from the window's first hour to its last, so the cursor and a pointer are placed by the same numbers (`PLOT`). A pure function of its inputs, read in a test without a chart library.
 */
export function timeDockOption(input: {
  rows: DockRow[];
  window: readonly [number, number];
  lang: Lang;
  colours: ChartColours;
}): EChartsCoreOption {
  const { rows, window, lang, colours } = input;
  const [from, to] = window;
  const [min, max] = dockRange(rows, window);
  const ticks = windowTicks(window, lang);
  const labels = new Map(ticks.map((t) => [t.hour, t.label]));
  const none = { silent: true, symbol: "none", animation: false } as const;
  const value = (v: number | undefined) => (finite(v) ? v : null);
  const days = daysOf(window);
  // The highlighted station is drawn last, over the others.
  const ordered = [...rows.filter((r) => !r.strong), ...rows.filter((r) => r.strong)];
  const lines = ordered.flatMap((r) => {
    const line = {
      ...none,
      type: "line",
      lineStyle: { color: r.colour, width: r.strong ? 1.6 : 1.2, opacity: r.strong ? 1 : 0.55 },
      z: r.strong ? 4 : 3,
    };
    if (dockMode(window) === "hour") {
      const data: [number, number | null][] = [];
      for (let h = from; h <= to; h++) data.push([h, value(r.values[h])]);
      return [{ ...line, id: `${r.key}|hour`, data }];
    }
    const median = { ...line, id: `${r.key}|median`, data: days.map(({ day, x }) => [x, value(r.band.median[day])]) };
    if (!r.strong) return [median];
    // The band: a transparent base at the daily minimum and the range stacked on it.
    return [
      {
        ...none,
        id: `${r.key}|band-base`,
        type: "line",
        stack: `band-${r.key}`,
        data: days.map(({ day, x }) => [x, value(r.band.min[day])]),
        lineStyle: { opacity: 0 },
        z: 2,
      },
      {
        ...none,
        id: `${r.key}|band`,
        type: "line",
        stack: `band-${r.key}`,
        data: days.map(({ day, x }) => {
          const lo = r.band.min[day];
          const hi = r.band.max[day];
          return [x, finite(lo) && finite(hi) ? hi - lo : null];
        }),
        lineStyle: { opacity: 0 },
        areaStyle: { color: r.wash },
        z: 2,
      },
      median,
    ];
  });
  // The unit is in the caption over the chart (the dock's chart names itself and its unit in one line).
  return {
    animation: false,
    grid: { left: PLOT.left, right: PLOT.right, top: PLOT.top, bottom: PLOT.bottom },
    xAxis: {
      type: "value",
      min: from,
      max: to,
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: {
        color: colours.mute,
        fontSize: 10,
        customValues: ticks.map((t) => t.hour),
        formatter: (v: number) => labels.get(v) ?? "",
        hideOverlap: true,
      },
    },
    yAxis: {
      type: "value",
      min,
      max,
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: {
        color: colours.mute,
        fontSize: 10,
        customValues: labelledTicks(min, max),
        formatter: (v: number) => nf(v, lang, 1),
      },
    },
    series: [
      {
        ...none,
        id: "zero",
        type: "line",
        data: [
          [from, 0],
          [to, 0],
        ],
        lineStyle: { color: colours.muteSoft, width: 0.5, type: [1.2, 1.2] },
        z: 1,
      },
      ...lines,
    ],
  };
}
