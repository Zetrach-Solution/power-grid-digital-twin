import { describe, expect, it } from "vitest";
import { dashArray, hourlySeriesOption, valueRange } from "@/lib/hourlySeriesOption";
import type { ChartSeries } from "@/lib/seriesColours";

const colours = {
  ink: "i",
  mute: "m",
  line: "l",
  accent: "a",
  accentWash: "w",
  muteSoft: "s",
  net: "n",
  pv: "p",
  demand: "d",
};
const day = Float32Array.from({ length: 48 }, (_, h) => (h < 24 ? h - 5 : 30 - h));
const net: ChartSeries = { id: "net", key: "net", values: day };
const pv: ChartSeries = { id: "pv", key: "pv", values: day.map((v) => v / 2), dash: "6 3" };
type Opt = {
  title: { text: string };
  xAxis: { data: number[]; axisLabel: { interval: (i: number) => boolean; formatter: (v: string) => string } };
  yAxis: { min: number; max: number; axisLabel: { customValues: number[] } };
  series: { id: string; data: number[]; lineStyle: { color: string; type: unknown } }[];
};
const option = (series: ChartSeries[], reference?: number) =>
  hourlySeriesOption({ series, domain: [0, 23], lang: "en", unit: "MW", reference, colours }) as Opt;

describe("the hourly series chart", () => {
  it("draws one line per series in the colour of its variable, with the dash of its station, and a zero line", () => {
    const o = option([net, pv]);
    expect(o.series.map((s) => s.id)).toEqual(["zero", "net", "pv"]);
    expect(o.series[1]!.lineStyle.color).toBe("n");
    expect(o.series[2]!.lineStyle.color).toBe("p");
    expect(o.series[1]!.lineStyle.type).toBe("solid");
    expect(o.series[2]!.lineStyle.type).toEqual([6, 3]);
    expect(o.series[1]!.data).toHaveLength(24);
    expect(o.series[0]!.data.every((v) => v === 0)).toBe(true);
  });
  it("takes its range from zero, the data and a reference line, and labels the range ends as values", () => {
    expect(valueRange([net], [0, 23])).toEqual([-5, 18]);
    expect(valueRange([net], [0, 23], 40)).toEqual([-5, 40]);
    expect(valueRange([{ ...net, values: new Float32Array(48) }], [0, 23])).toEqual([0, 1]);
    const o = option([net]);
    expect(o.yAxis.min).toBe(-5);
    expect(o.yAxis.max).toBe(18);
    expect(o.yAxis.axisLabel.customValues).toContain(-5);
    expect(o.yAxis.axisLabel.customValues).toContain(18);
  });
  it("marks an hour every six hours, with the unit at the top left", () => {
    const o = option([net]);
    const shown = o.xAxis.data.filter((_, i) => o.xAxis.axisLabel.interval(i));
    expect(shown).toEqual([0, 6, 12, 18]);
    expect(o.xAxis.axisLabel.formatter("6")).toBe("06:00");
    expect(o.title.text).toBe("MW");
  });
  it("reads a dash pattern as a dash array", () => {
    expect(dashArray(undefined)).toBe("solid");
    expect(dashArray("4 3")).toEqual([4, 3]);
  });
});
