import { describe, expect, it } from "vitest";
import { dailyProfile, heatCellOf, heatCells, quantileSorted, windowDuration } from "./derivedViews";

// Two days of hours: day 0 is the hour of the day itself, day 1 is ten more; hour 30 (day 1, 06:00) has no value.
const hours = Float32Array.from({ length: 72 }, (_, h) => (h === 30 ? Number.NaN : (h % 24) + (h >= 24 ? 10 : 0)));

describe("windowDuration", () => {
  it("sorts the window's hours from highest to lowest and puts a missing hour at the end, never as zero", () => {
    const d = windowDuration(hours, [24, 47]);
    expect(d.length).toBe(24);
    expect(d[0]).toBe(33);
    expect(d[22]).toBe(10);
    expect(Number.isNaN(d[23]!)).toBe(true);
    for (let i = 1; i < 23; i++) expect(d[i]!).toBeLessThanOrEqual(d[i - 1]!);
  });
  it("reads only the window", () => {
    expect([...windowDuration(hours, [0, 2])]).toEqual([2, 1, 0]);
  });
});

describe("quantileSorted", () => {
  it("interpolates between the two nearest ranks", () => {
    expect(quantileSorted([0, 10], 0.1)).toBeCloseTo(1);
    expect(quantileSorted([0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100], 0.9)).toBeCloseTo(90);
    expect(quantileSorted([5], 0.9)).toBe(5);
    expect(Number.isNaN(quantileSorted([], 0.5))).toBe(true);
  });
});

describe("dailyProfile", () => {
  it("takes each hour of the day over the window's days, leaving out a day with no value", () => {
    const p = dailyProfile(hours, [0, 47]);
    expect(p.mean[0]).toBeCloseTo(5);
    expect(p.count[0]).toBe(2);
    // 06:00 has a value on day 0 only.
    expect(p.count[6]).toBe(1);
    expect(p.mean[6]).toBeCloseTo(6);
    expect(p.p10[0]).toBeCloseTo(1);
    expect(p.p90[0]).toBeCloseTo(9);
  });
  it("is NaN at an hour of the day the window does not reach", () => {
    const p = dailyProfile(hours, [0, 5]);
    expect(p.count[5]).toBe(1);
    expect(Number.isNaN(p.mean[6]!)).toBe(true);
  });
});

describe("heatCells", () => {
  it("has a column for every day the window touches, and blank cells outside it", () => {
    const c = heatCells(hours, [20, 50]);
    expect(c.firstDay).toBe(0);
    expect(c.days).toBe(3);
    expect(Number.isNaN(c.cells[19]!)).toBe(true);
    expect(c.cells[20]).toBe(20);
    expect(c.cells[24 + 5]).toBe(15);
    expect(Number.isNaN(c.cells[24 + 6]!)).toBe(true);
    expect(c.cells[48 + 2]).toBe(12);
    expect(Number.isNaN(c.cells[48 + 3]!)).toBe(true);
  });
  it("places an hour in its cell, and no cell for an hour outside the days", () => {
    const c = heatCells(hours, [24, 71]);
    expect(heatCellOf(30, c)).toEqual({ day: 0, row: 6 });
    expect(heatCellOf(71, c)).toEqual({ day: 1, row: 23 });
    expect(heatCellOf(5, c)).toBeNull();
  });
});
