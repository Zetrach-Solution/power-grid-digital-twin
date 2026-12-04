/** The daily minimum, maximum and median of an hourly year (24 hours a day): what the year profile draws as a band with a line. A day with no finite hour is NaN. */
export interface DailyBand {
  min: Float32Array;
  max: Float32Array;
  median: Float32Array;
}

export function dailyBand(hourly: ArrayLike<number>): DailyBand {
  const days = Math.floor(hourly.length / 24);
  const min = new Float32Array(days);
  const max = new Float32Array(days);
  const median = new Float32Array(days);
  for (let d = 0; d < days; d++) {
    const day: number[] = [];
    for (let h = 0; h < 24; h++) {
      const v = hourly[d * 24 + h]!;
      if (Number.isFinite(v)) day.push(v);
    }
    if (day.length === 0) {
      min[d] = max[d] = median[d] = Number.NaN;
      continue;
    }
    day.sort((a, b) => a - b);
    min[d] = day[0]!;
    max[d] = day[day.length - 1]!;
    const m = day.length >> 1;
    median[d] = day.length % 2 ? day[m]! : (day[m - 1]! + day[m]!) / 2;
  }
  return { min, max, median };
}
