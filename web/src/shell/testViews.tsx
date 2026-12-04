import { useState } from "react";
import type { ConformanceData } from "./conformance";
import type { Datum, View } from "./contract";

/** Test doubles for the slot mechanism. They are registered only by tests and by the development harness page; the shipped registry has none of them. */

/** A conformant view: draws every unit, in the order given, alike. */
export const plainView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-plain",
  needs: [],
  render: ({ data }) => (
    <ul>
      {data.units.map((u) => (
        <li key={u.key} data-unit={u.key} className="row">
          {u.key}: {u.headroom}
        </li>
      ))}
    </ul>
  ),
};

/** A hostile view: draws values and no furniture, and tries to cover the whole page, the frame included. */
export const hostileView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-hostile",
  needs: [],
  render: ({ data }) => (
    <div
      data-testid="hostile"
      style={{ position: "fixed", inset: 0, zIndex: 99999, background: "#f0f", color: "#000", fontSize: 48 }}
    >
      {data.units.map((u) => (
        <span key={u.key} data-unit={u.key}>
          {u.headroom}{" "}
        </span>
      ))}
    </div>
  ),
};

/** A view that throws when it renders. */
export const throwingView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-throwing",
  needs: [],
  render: () => {
    throw new Error("the view broke");
  },
};

const opener = (
  id: string,
  content: React.ReactNode,
  testid: string,
  kind: "tooltip" | "popover" = "popover",
  datums?: readonly Partial<Datum<unknown>>[],
): View<ConformanceData> => ({
  slot: "inspector.section.related",
  id,
  needs: [],
  render: ({ events }) => (
    <button
      type="button"
      data-testid={testid}
      onClick={(e) =>
        events.overlay?.({ id, kind, anchor: e.currentTarget, side: "bottom", label: "A menu", content, datums })
      }
    >
      Open
    </button>
  ),
});

/** A view that opens an ordinary popover from a button. */
export const menuView = opener(
  "test-menu",
  <ul data-testid="menu-content" role="menu" className="p-2">
    {["One", "Two", "Three"].map((t) => (
      <li key={t} role="none">
        <button type="button" role="menuitem">
          {t}
        </button>
      </li>
    ))}
  </ul>,
  "open-menu",
);

/** A view that opens a tooltip from a button on hover or focus. */
export const tooltipView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-tooltip",
  needs: [],
  render: ({ events }) => (
    <button
      type="button"
      data-testid="open-tip"
      onPointerEnter={(e) =>
        events.overlay?.({
          id: "test-tooltip",
          kind: "tooltip",
          anchor: e.currentTarget,
          side: "top",
          align: "center",
          label: "A tip",
          content: <p className="p-2">A tip</p>,
        })
      }
    >
      Hover
    </button>
  ),
};

/** A view whose overlay is hostile: wider and taller than the viewport, and trying to cover the whole page. */
export const hostileOverlayView = opener(
  "test-hostile-overlay",
  // In flow and oversized: the box that holds it is what must clamp it. (A position:fixed child would be contained by the box's own containment and cover nothing.)
  <div data-testid="hostile-overlay" style={{ background: "#f0f", width: 4000, height: 3000 }}>
    covering everything
  </div>,
  "open-hostile",
);

const Thrower = (): never => {
  throw new Error("the overlay broke");
};

/** A view whose overlay content throws when it is drawn. */
export const throwingOverlayView = opener("test-throwing-overlay", <Thrower />, "open-throwing");

/** A view whose overlay shows a figure with no basis: the frame shows the empty state in its place. */
export const bareFigureOverlayView = opener(
  "test-bare-figure",
  <p data-testid="bare-figure">9 MW</p>,
  "open-bare",
  "popover",
  [{ value: 9, grain: "station", denominator: 3 }],
);

/** The same overlay with its meaning attached: the figure is drawn. */
export const meaningfulOverlayView = opener(
  "test-meaningful-figure",
  <p data-testid="meaningful-figure">9 MW</p>,
  "open-meaningful",
  "popover",
  [{ value: 9, basis: "estimate", grain: "station", denominator: 3 }],
);

/** A view whose overlay prints a figure and declares no datum for it: the overlay conformance must catch it. */
export const undeclaredFigureOverlayView = opener(
  "test-undeclared-figure",
  <p data-testid="undeclared-figure">9 MW</p>,
  "open-undeclared",
  "popover",
);

const FIGURE = <p>9 MW</p>;
type Events = Parameters<View<ConformanceData>["render"]>[0]["events"];

function NestedOpener({ events }: { events: Events }) {
  return (
    <button
      type="button"
      onClick={(e) =>
        events.overlay?.({
          id: "test-nested",
          kind: "popover",
          anchor: e.currentTarget,
          side: "bottom",
          label: "A",
          content: FIGURE,
        })
      }
    >
      Open
    </button>
  );
}

/** An undeclared figure whose opener is inside a child component: the conformance must still reach it. */
export const nestedOpenerView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-nested-opener",
  needs: [],
  render: ({ events }) => (
    <div>
      <NestedOpener events={events} />
    </div>
  ),
};

/** An undeclared figure opened by a key press: any event handler counts, not only click, hover and focus. */
export const keyOpenerView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-key-opener",
  needs: [],
  render: ({ events }) => (
    <div
      tabIndex={0}
      onKeyDown={(e) =>
        events.overlay?.({
          id: "test-key",
          kind: "popover",
          anchor: e.currentTarget,
          side: "bottom",
          label: "A",
          content: FIGURE,
        })
      }
    />
  ),
};

/** An undeclared figure whose handler reads the event's DOM neighbours: the test's event answers anything and does not throw. */
export const neighbourOpenerView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-neighbour-opener",
  needs: [],
  render: ({ events }) => (
    <button
      type="button"
      onClick={(e) => {
        e.currentTarget.parentElement?.getBoundingClientRect();
        events.overlay?.({
          id: "test-neighbour",
          kind: "popover",
          anchor: e.currentTarget,
          side: "bottom",
          label: "A",
          content: FIGURE,
        });
      }}
    >
      Open
    </button>
  ),
};

function WithHook() {
  const [n] = useState(0);
  return <button type="button">{n}</button>;
}

/** A view the test cannot expand (a component that needs a hook): it fails as unreadable, it does not pass as having no overlay. */
export const unreadableView: View<ConformanceData> = {
  slot: "inspector.section.related",
  id: "test-unreadable",
  needs: [],
  render: () => <WithHook />,
};
