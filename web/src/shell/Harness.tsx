import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { conformanceData, conformanceShared, conformanceTokens } from "./conformance";
import type { View } from "./contract";
import { BookOpen, Database, LayoutDashboard, Map, Table2 } from "lucide-react";
import { ControlFrame } from "./ControlFrame";
import { FrameSkeleton } from "./FrameSkeleton";
import { useShellTheme } from "./theme";
import { InspectorDock } from "./InspectorDock";
import { Rail, type RailItem } from "./Rail";
import { SlotFrame } from "./SlotFrame";
import {
  bareFigureOverlayView,
  hostileOverlayView,
  hostileView,
  meaningfulOverlayView,
  menuView,
  plainView,
  throwingOverlayView,
  throwingView,
  tooltipView,
} from "./testViews";

/**
 * The development harness for the slot mechanism: one slot, filled by a test double chosen in the address (`?view=plain|hostile|throwing|menu|tooltip|hostileoverlay|throwingoverlay|barefigure|meaningful`; `?look=control&theme=dark|light` puts the slot inside a frame with that look), the inspector dock (`?dock=1`), the whole frame (`?frame=1`), or the frame skeleton (`?skeleton=1`), beside page text the view must not cover.
 * It exists only where Vite's development flag is on (src/App.tsx); a production build does not contain it. The end-to-end tests walk it (e2e/slots.spec.ts).
 */
const VIEWS: Record<string, View<typeof conformanceData>> = {
  plain: plainView,
  hostile: hostileView,
  throwing: throwingView,
  menu: menuView,
  tooltip: tooltipView,
  hostileoverlay: hostileOverlayView,
  throwingoverlay: throwingOverlayView,
  barefigure: bareFigureOverlayView,
  meaningful: meaningfulOverlayView,
};

const DOCK_LABELS = {
  resize: "Resize the inspector",
  collapse: "Collapse the inspector",
  expand: "Expand the inspector",
  close: "Close the inspector",
  sheet: "Change the height of the sheet",
};
const RAIL: RailItem[] = [
  { path: "/", label: "Overview", icon: LayoutDashboard, group: "work" },
  { path: "/map", label: "Map", icon: Map, group: "work" },
  { path: "/data", label: "Stations", icon: Table2, group: "lookup" },
  { path: "/data/download", label: "Data", icon: Database, group: "lookup" },
  { path: "/docs", label: "Docs", icon: BookOpen, group: "foot" },
];

export default function SlotsHarness() {
  const [params] = useSearchParams();
  const [, setTick] = useState(0);
  const [theme] = useShellTheme();
  // On a tablet or phone the inspector shows once something is selected: the harness's map has one button for it.
  const [selected, setSelected] = useState(false);
  if (params.get("skeleton"))
    return (
      <div className="fixed inset-0 z-50 overflow-hidden bg-bg">
        <FrameSkeleton />
      </div>
    );
  if (params.get("frame"))
    return (
      // The whole viewport, over the page's own shell: the frame's ground is the frame's, not the page's light one, and nothing of the page shows around it.
      <div className="fixed inset-0 z-50 overflow-hidden bg-bg" data-look="control" data-theme={theme}>
        <ControlFrame
          theme={theme}
          topBar={<span className="px-3">Top bar</span>}
          scopeBar={<span className="px-3">Scope bar</span>}
          rail={<Rail items={RAIL} label="Navigation" search="" />}
          main={
            <InspectorDock
              map={
                <div className="relative h-full bg-bg p-3 text-ink">
                  {/* The map's own surface: a tap on it (not on what lies over it) is a tap on the map. */}
                  <canvas className="absolute inset-0 h-full w-full" />
                  <span className="relative">Map</span>{" "}
                  <button
                    type="button"
                    className="relative ml-2 rounded border border-line px-2"
                    data-testid="harness-select"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelected(true);
                    }}
                  >
                    Select
                  </button>
                </div>
              }
              inspector={<p className="p-3">Inspector</p>}
              labels={DOCK_LABELS}
              open={selected}
              onClose={() => setSelected(false)}
            />
          }
          statusBar={<span className="px-3">Status bar</span>}
        />
      </div>
    );
  if (params.get("dock"))
    return (
      <div className="h-full w-full">
        <InspectorDock
          map={<div data-testid="harness-map" className="h-full bg-bg" />}
          inspector={<p className="p-3">The inspector</p>}
          labels={{
            resize: "Resize the inspector",
            collapse: "Collapse the inspector",
            expand: "Expand the inspector",
            close: "Close the inspector",
            sheet: "Change the height of the sheet",
          }}
        />
      </div>
    );
  const view = VIEWS[params.get("view") ?? "plain"] ?? plainView;
  const broken = params.get("datum") === "no-basis";
  const data = broken
    ? { ...conformanceData, datums: [{ value: 9, grain: "station", denominator: 3 }] }
    : conformanceData;
  return (
    <div
      className="flex h-full flex-col gap-3 p-3"
      data-look={params.get("look") ?? undefined}
      data-theme={params.get("theme") ?? undefined}
    >
      {/* The control look's tokens arrive with the frame; until then the harness gives the two themes distinct surfaces so a test can tell which one an overlay took. */}
      <style>{`[data-look="control"][data-theme="dark"]{--surface:222 20% 12%}[data-look="control"][data-theme="light"]{--surface:0 0% 98%}`}</style>
      <button type="button" data-testid="rerender" className="sr-only" onClick={() => setTick((n) => n + 1)}>
        Render again
      </button>
      <h1 data-testid="harness-page-text" className="text-base font-semibold">
        The page around the slot
      </h1>
      <div className="h-64 w-72 border border-line">
        <SlotFrame
          slot="inspector.section.related"
          view={view}
          data={data}
          shared={conformanceShared}
          tokens={conformanceTokens}
          params={{}}
          events={{}}
          box={{ width: 288, height: 256, dense: false }}
          furniture={{
            after: ["Hourly values are not validated.", "A screening value, not a connection study."],
            link: { href: "/docs/method", label: "Method" },
          }}
          emptyText="Nothing to show."
          onError={(m) => window.dispatchEvent(new CustomEvent("slot-log", { detail: m }))}
          className="flex h-full min-h-0 flex-col"
        />
      </div>
    </div>
  );
}
