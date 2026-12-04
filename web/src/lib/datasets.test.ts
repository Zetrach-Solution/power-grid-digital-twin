import { describe, expect, it } from "vitest";
import type { Dataset } from "@/data/types";
import { copyKeys, groupsOf, matches, sizeLabel } from "./datasets";

const ds = (id: string, group: Dataset["group"], columns: string[]): Dataset => ({
  id,
  group,
  copy: `workbench.Dataset, ${id}`,
  description: `The ${id} description.`,
  unit: "MW",
  grain: "station_hour",
  period: { fiscalYear: 2024 },
  areas: 10,
  stations: 3,
  columns: columns.map((name) => ({ name, description: `The ${name} column.`, type: "real", unit: null })),
  files: [],
});

describe("the Data page's reading of the catalogue", () => {
  it("finds a dataset by a column's name, its title or one line, and every word must be found", () => {
    const pv = ds("pv", "estimate", ["station_key", "estimated_pv_mw"]);
    expect(matches(pv, "estimated_pv_mw", "PV title", "one line")).toBe(true);
    expect(matches(pv, "ＰＶ", "PV title", "one line")).toBe(true); // full-width letters fold to plain ones
    expect(matches(pv, "pv net", "PV title", "one line")).toBe(false);
    expect(matches(pv, "  ", "PV title", "one line")).toBe(true);
    expect(matches(pv, "太陽光", "推計太陽光発電", "one line")).toBe(true); // cjk-ok: ja-ui
  });

  it("keeps the groups in the order the catalogue serves its rows, and holds no order of its own", () => {
    const rows = [ds("a", "register_grid", []), ds("b", "estimate", []), ds("c", "register_grid", [])];
    expect(groupsOf(rows).map((g) => [g.group, g.rows.map((r) => r.id)])).toEqual([
      ["register_grid", ["a", "c"]],
      ["estimate", ["b"]],
    ]);
  });

  it("reads the copy key prefix as a namespace and two rows", () => {
    expect(copyKeys(ds("x", "estimate", []))).toEqual({
      ns: "workbench",
      title: "Dataset, x, title",
      summary: "Dataset, x, summary",
    });
  });

  it("states a size in kB under 1 MB and in MB above, to three significant digits", () => {
    expect(sizeLabel(118_494_143, "en")).toBe("118 MB");
    expect(sizeLabel(79_658, "en")).toBe("79.7 kB");
    expect(sizeLabel(661_652, "ja")).toMatch(/^662\s?[kK]B$/); // the Japanese locale writes KB
  });
});
