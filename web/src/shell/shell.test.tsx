import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import {
  conformanceData,
  conformanceShared,
  conformanceTokens,
  headroomConformance,
  overlayConformance,
} from "./conformance";
import { SLOTS, hasMeaning, type View } from "./contract";
import { createRegistry } from "./registry";
import { SlotFrame } from "./SlotFrame";
import {
  bareFigureOverlayView,
  hostileView,
  keyOpenerView,
  meaningfulOverlayView,
  menuView,
  neighbourOpenerView,
  nestedOpenerView,
  plainView,
  throwingView,
  undeclaredFigureOverlayView,
  unreadableView,
} from "./testViews";

type Data = typeof conformanceData;
const SLOT = "inspector.section.related" as const;
const furniture = {
  before: ["Lens: station (estimated)"],
  after: ["Hourly values are not validated.", "A screening value, not a connection study."],
  link: { href: "/docs/method", label: "Method" },
};
const frame = (view: View<Data>, data: Data = conformanceData) =>
  renderToStaticMarkup(
    <SlotFrame
      slot={SLOT}
      view={view}
      data={data}
      shared={conformanceShared}
      tokens={conformanceTokens}
      params={{}}
      events={{}}
      box={{ width: 320, height: 240, dense: false }}
      furniture={furniture}
      emptyText="Nothing to show."
      onError={() => {}}
    />,
  );

describe("the registry", () => {
  it("resolves the default, and the configured view when it is registered under that slot", () => {
    const log = vi.fn();
    const r = createRegistry({ [SLOT]: "test-plain" }, log);
    r.register(plainView);
    r.register({ ...plainView, id: "test-other" });
    expect(r.resolve(SLOT)?.id).toBe("test-plain");
    expect(r.resolve(SLOT, { views: { [SLOT]: "test-other" } })?.id).toBe("test-other");
    expect(log).not.toHaveBeenCalled();
  });

  it("falls back to the default for an unknown choice, and tells the operator's log, not the member", () => {
    const log = vi.fn();
    const r = createRegistry({ [SLOT]: "test-plain" }, log);
    r.register(plainView);
    expect(r.resolve(SLOT, { views: { [SLOT]: "nope" } })?.id).toBe("test-plain");
    expect(log).toHaveBeenCalledWith(expect.stringContaining("nope"));
  });

  it("does not take a view for another slot as the choice", () => {
    const log = vi.fn();
    const r = createRegistry({ [SLOT]: "test-plain" }, log);
    r.register(plainView);
    r.register({ ...plainView, slot: "inspector.section.year", id: "test-year" });
    expect(r.resolve(SLOT, { views: { [SLOT]: "test-year" } })?.id).toBe("test-plain");
  });

  it("refuses a view that does not conform: not a slot, no id, a version or a state in its id, no render", () => {
    const log = vi.fn();
    const r = createRegistry({}, log);
    const bad = [
      { ...plainView, slot: "map.overlay" as never },
      { ...plainView, id: "" },
      { ...plainView, id: "year-band-v2" },
      { ...plainView, id: "year_band_new" },
      { ...plainView, id: "year-band-final" },
      { ...plainView, render: undefined as never },
    ];
    for (const v of bad) expect(r.register(v)).toBe(false);
    expect(r.all()).toHaveLength(0);
    expect(log).toHaveBeenCalledTimes(bad.length);
    expect(r.register({ ...plainView, id: "year-band" })).toBe(true);
  });

  it("reports the slots with no registered default", () => {
    const r = createRegistry({ [SLOT]: "test-plain" }, () => {});
    expect(r.missingDefaults()).toHaveLength(SLOTS.length);
    r.register(plainView);
    expect(r.missingDefaults()).toEqual(SLOTS.filter((s) => s !== SLOT));
  });
});

describe("a datum's meaning", () => {
  it("needs its basis, its grain and a denominator", () => {
    expect(hasMeaning({ value: 1, basis: "estimate", grain: "hour", denominator: 4 })).toBe(true);
    expect(hasMeaning({ value: 1, grain: "hour", denominator: 4 })).toBe(false);
    expect(hasMeaning({ value: 1, basis: "estimate", denominator: 4 })).toBe(false);
    expect(hasMeaning({ value: 1, basis: "estimate", grain: "hour" })).toBe(false);
    expect(hasMeaning({ value: 1, basis: "estimate", grain: "hour", denominator: 0 })).toBe(false);
    expect(hasMeaning({ value: 1, basis: "guess" as never, grain: "hour", denominator: 4 })).toBe(false);
    expect(hasMeaning(null)).toBe(false);
  });
});

describe("the slot frame", () => {
  it("draws the furniture around a conformant view and the view in a contained body", () => {
    const html = frame(plainView);
    for (const line of furniture.after) expect(html).toContain(line);
    expect(html).toContain('href="/docs/method"');
    expect(html).toContain("data-slot-body");
    expect(html).toContain("[contain:layout_paint_style]");
    expect(html.indexOf("data-slot-body")).toBeLessThan(html.indexOf("data-slot-furniture="));
  });

  it("draws a line the frame places above the body, before it", () => {
    const html = frame(plainView);
    expect(html).toContain("Lens: station (estimated)");
    expect(html.indexOf("Lens: station (estimated)")).toBeLessThan(html.indexOf("data-slot-body"));
  });

  it("draws a replaced view and keeps every furniture line (acceptance 3)", () => {
    const html = frame({ ...plainView, id: "test-double" });
    expect(html).toContain('data-view="test-double"');
    for (const line of furniture.after) expect(html).toContain(line);
  });

  it("keeps the furniture, outside the contained body, when a hostile view draws values and no furniture (acceptance 6, structure)", () => {
    const html = frame(hostileView);
    const body = html.slice(html.indexOf("data-slot-body"), html.indexOf("data-slot-furniture="));
    expect(body).toContain("position:fixed");
    for (const line of furniture.after) {
      expect(html).toContain(line);
      expect(body).not.toContain(line);
    }
  });

  it("shows the empty state and never calls the view when a datum has no basis, no grain or no denominator (acceptance 7)", () => {
    const render = vi.fn(() => <p>9 MW</p>);
    const view: View<Data> = { ...plainView, id: "test-spy", render };
    const broken = [
      { value: 9, grain: "station", denominator: 3 },
      { value: 9, basis: "estimate" as const, denominator: 3 },
      { value: 9, basis: "estimate" as const, grain: "station" },
    ];
    for (const datum of broken) {
      const html = frame(view, { ...conformanceData, datums: [datum] });
      expect(html).toContain("Nothing to show.");
      expect(html).not.toContain("9 MW");
      for (const line of furniture.after) expect(html).toContain(line);
    }
    expect(render).not.toHaveBeenCalled();
  });
});

const unitList = (
  id: string,
  draw: (u: Data["units"][number], i: number) => React.ReactElement,
  sort = false,
): View<Data> => ({
  ...plainView,
  id,
  render: ({ data }) => (
    <ul>{(sort ? [...data.units].sort((a, b) => b.headroom - a.headroom) : data.units).map((u, i) => draw(u, i))}</ul>
  ),
});

describe("the headroom conformance (spec section 3, rule 4)", () => {
  it("passes a view that draws the units alike, with no rank number, no best mark and no sum", () => {
    expect(headroomConformance(plainView)).toEqual([]);
  });

  it("passes an ordering by value and catches a rank number, a highlight and a sum", () => {
    const sorted = unitList(
      "test-sorted",
      (u) => (
        <li key={u.key} data-unit={u.key}>
          {u.headroom}
        </li>
      ),
      true,
    );
    const ranked = unitList("test-ranked", (u, i) => (
      <li key={u.key} data-unit={u.key} data-rank={i}>
        {u.headroom}
      </li>
    ));
    const lit = unitList("test-lit", (u) => (
      <li key={u.key} data-unit={u.key} className={u.headroom > 50 ? "hot" : "row"}>
        {u.headroom}
      </li>
    ));
    const summed: View<Data> = {
      ...plainView,
      id: "test-summed",
      render: ({ data }) => <p>Total {data.units.reduce((s, u) => s + u.headroom, 0)} MW</p>,
    };
    expect(headroomConformance(sorted)).toEqual([]);
    expect(headroomConformance(ranked).join()).toContain("rank number");
    expect(headroomConformance(lit).join()).toContain("alike");
    expect(headroomConformance(summed).join()).toContain("sum or the mean");
  });

  it("passes a view that prints the values without marking its units, and catches a mean", () => {
    const unmarked: View<Data> = {
      ...plainView,
      id: "test-unmarked",
      render: ({ data }) => <p>{data.units.map((u) => u.headroom).join(", ")}</p>,
    };
    const mean: View<Data> = {
      ...plainView,
      id: "test-mean",
      render: ({ data }) => <p>Average {data.units.reduce((s, u) => s + u.headroom, 0) / data.units.length} MW</p>,
    };
    expect(headroomConformance(unmarked)).toEqual([]);
    expect(headroomConformance(mean).join()).toContain("sum or the mean");
  });

  it("holds for every view in a registry (the test that runs on all registered views)", () => {
    const r = createRegistry({}, () => {});
    r.register(plainView);
    r.register(hostileView);
    for (const v of r.all()) expect(headroomConformance(v), v.id).toEqual([]);
  });

  it("a throwing view throws when rendered outside the frame, which is why the frame has a boundary", () => {
    expect(() => headroomConformance(throwingView)).toThrow("the view broke");
  });
});

describe("the overlay conformance (an overlay's figure must be declared)", () => {
  it("fails a view whose overlay prints a figure and declares no datum", () => {
    expect(overlayConformance(undeclaredFigureOverlayView)).toEqual([
      "overlay test-undeclared-figure prints a figure and declares no datum for it",
    ]);
  });
  it("reaches an undeclared figure wherever its opener is: in a child component, on a key press, in a handler that reads the event's neighbours", () => {
    expect(overlayConformance(nestedOpenerView)).toEqual([
      "overlay test-nested prints a figure and declares no datum for it",
    ]);
    expect(overlayConformance(keyOpenerView)).toEqual([
      "overlay test-key prints a figure and declares no datum for it",
    ]);
    expect(overlayConformance(neighbourOpenerView)).toEqual([
      "overlay test-neighbour prints a figure and declares no datum for it",
    ]);
  });
  it("fails a view it cannot expand instead of passing it", () => {
    expect(overlayConformance(unreadableView)).toEqual([
      "cannot inspect WithHook: it cannot be expanded without a DOM",
    ]);
  });
  it("passes an overlay that declares its figure (the frame then checks its meaning), and one that prints none", () => {
    expect(overlayConformance(meaningfulOverlayView)).toEqual([]);
    expect(overlayConformance(bareFigureOverlayView)).toEqual([]); // declared, though without a basis: the frame's own check shows the empty state
    expect(overlayConformance(menuView)).toEqual([]);
  });
});
