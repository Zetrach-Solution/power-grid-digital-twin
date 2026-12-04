import type { Variable } from "@/data/types";

export interface ChartSeries {
  id: Variable;
  /** Unique within the chart: the variable, and the station when several are compared. */
  key: string;
  values: Float32Array;
  /** SVG dash pattern (for example 6 3); a compared station gets its own, the variable keeps its colour. */
  dash?: string;
}
