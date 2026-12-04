import type { EChartsCoreOption } from "echarts/core";
import type { Lang } from "@/data/types";
import type { ChartColours } from "@/lib/chartTheme";
import type { ChartSeries } from "@/lib/seriesColours";
import { labelledTicks } from "@/lib/ticks";
import { nf, timeTicks } from "@/lib/time";

/** The plot is inset by these many pixels from the box of the chart: room for the value labels at the left, the hour labels below, and the unit above. */
export const PLOT = { left: 40, right: 16, top: 16, bottom: 20 } as const;

/** The vertical range of a chart over a window: zero and the data (and a reference line) in it. Cursor and reference positions are read from the same numbers. */
export function valueRange(series: ChartSeries[], domain: [number, number], reference?: number): [number, number] {
  let min = 0;
  let max = 0;
  for (const s of series)
    for (let h = domain[0]; h <= domain[1]; h++) {
      const v = s.values[h] ?? 0;
      if (v < min) min = v;
      if (v > max) max = v;
    }
  if (reference !== undefined) max = Math.max(max, reference);
  return [min, max > min ? max : min + 1];
}

/** An SVG dash pattern (for example 6 3) as the dash array the renderer takes; a solid line where there is none. */
export const dashArray = (dash: string | undefined): number[] | "solid" =>
  dash ? dash.split(/\s+/).map(Number).filter(Number.isFinite) : "solid";

/**
 * The hourly series chart as a chart option: one line per series over the hours of a window (the colour is the variable, the dash is the station), a dashed zero line, a value axis with
 * its round ticks and the range ends, hour marks every six hours (every day over more than two), and the unit at the top left. The cursor and a reference line are drawn by the component
 * over the plot, from `valueRange` and `PLOT`. A pure function of its inputs, so it is read in a test without a chart library.
 */
export function hourlySeriesOption(input: {
  series: ChartSeries[];
  domain: [number, number];
  lang: Lang;
  unit: string;
  reference?: number;
  colours: ChartColours;
}): EChartsCoreOption {
  const { series, domain, lang, unit, reference, colours } = input;
  const [from, to] = domain;
  const [min, max] = valueRange(series, domain, reference);
  const hours = Array.from({ length: to - from + 1 }, (_, i) => from + i);
  const marks = new Map(timeTicks(domain, lang).map((t) => [t.hour, t.label]));
  const none = { silent: true, symbol: "none", animation: false } as const;
  return {
    animation: false,
    title: {
      text: unit,
      left: 0,
      top: 0,
      padding: 0,
      textStyle: { color: colours.mute, fontSize: 10, fontWeight: "normal" },
    },
    grid: { left: PLOT.left, right: PLOT.right, top: PLOT.top, bottom: PLOT.bottom },
    xAxis: {
      type: "category",
      data: hours,
      boundaryGap: false,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: colours.mute,
        fontSize: 10,
        interval: (index: number) => marks.has(from + index),
        formatter: (v: string) => marks.get(Number(v)) ?? "",
        hideOverlap: false,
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
        data: hours.map(() => 0),
        lineStyle: { color: colours.muteSoft, width: 0.5, type: [1.2, 1.2] },
        z: 1,
      },
      ...series.map((s) => ({
        ...none,
        id: s.key,
        type: "line",
        data: hours.map((h) => s.values[h] ?? 0),
        lineStyle: { color: colours[s.id], width: 1.6, type: dashArray(s.dash) },
        z: 2,
      })),
    ],
  };
}
