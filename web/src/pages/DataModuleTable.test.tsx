import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

// The page module reads the address at load, as the build does in a browser; the node environment has no window.
vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = { location: { search: "" } };
});
import { Table } from "./DataModule";

type Props = Parameters<typeof Table>[0];

const props = (orderServed: boolean): Props => ({
  rows: [],
  total: 0,
  lang: "en",
  t: ((k: string) => k) as Props["t"],
  has: () => true,
  share: undefined,
  areaName: (a) => a,
  sortState: () => "none",
  sortBy: () => {},
  orderServed,
  open: () => {},
  ticked: new Set(),
  setTicked: () => {},
  showOnMap: () => {},
  active: null,
  caveatTip: undefined,
});

const header = (orderServed: boolean) => renderToStaticMarkup(<Table {...props(orderServed)} />);

describe("the table header where the order's rows are not served", () => {
  it("keeps the register's sort buttons and draws the two headroom columns as plain labels", () => {
    const html = header(false);
    for (const c of ["station", "area", "municipality"]) expect(html, c).toContain(`data-testid="grid-sort-${c}"`);
    expect(html).not.toContain('data-testid="grid-sort-load"');
    expect(html).not.toContain('data-testid="grid-sort-generation"');
    // The plain headroom headers carry no aria-sort; the register's do.
    expect(html.match(/aria-sort=/g)?.length ?? 0).toBeGreaterThan(0);
  });
  it("offers all the sort buttons where they are served", () => {
    const html = header(true);
    for (const c of ["station", "area", "municipality", "load", "generation"])
      expect(html, c).toContain(`data-testid="grid-sort-${c}"`);
  });
});
