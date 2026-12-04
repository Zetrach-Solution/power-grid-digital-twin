import type { Variable } from "@/data/types";

/** The copy row for each series variable: "Variable, <this>" in the workbench-controls rows. */
export const VARIABLE_ROW: Record<Variable, string> = { net: "net flow", pv: "PV", demand: "total demand" };
