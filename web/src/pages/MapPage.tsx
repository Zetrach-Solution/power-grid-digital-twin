import { useSearchParams } from "react-router-dom";
import { InspectorFrame } from "@/inspector/InspectorFrame";
import { ControlCanvas } from "@/shell/ControlCanvas";
import { ScreenControl } from "@/shell/ScreenControl";
import { SizeMarkControl } from "@/shell/SizeMarkControl";
import { ResourceTypeControl } from "@/shell/ResourceTypeControl";
import { useGrid } from "@/state/store";
import { DisplayControl } from "@/regions/FunctionRegion";
import { MapRegion } from "@/regions/MapRegion";
import { TimeRegion } from "@/regions/TimeRegion";
import { HeadroomFunctionRegion } from "@/regions/headroom/HeadroomFunction";
import { HeadroomMapRegion } from "@/regions/headroom/HeadroomMap";
import { HeadroomStrip, useHeadroomStrip } from "@/regions/headroom/HeadroomStrip";
import { NetScope, useNetScopeBar } from "@/regions/NetScope";
import { useUrlSync } from "@/state/useUrlSync";

/** The net-flow layers (net flow, PV, total demand) in the Control frame. */
function NetFlowLayer() {
  // The opening view is the national scope with nothing selected; the opening hour is still the lowest-net-flow hour.
  useUrlSync({ openWithStation: false });
  const { focus, select } = useGrid();
  const scope = useNetScopeBar();
  return (
    <ControlCanvas
      title="Navigation, net-flow analysis"
      scopeBar={scope ? <NetScope /> : undefined}
      map={<MapRegion />}
      // The details panel holds the selection only (Zetrach-Solution/power-grid-dt-history#1805, slice 3): the map's own tools are under Display in the toolbar.
      inspector={<InspectorFrame layer="net" onClose={() => select(null)} />}
      time={<TimeRegion showCursor />}
      // The screen is the one screening entry in the toolbar, and Display holds the area filter, the layers and the scale; on a phone both head the sheet's controls, and once a screen is
      // set it sits in the sheet's head with its tag in the flow.
      toolbar={
        <>
          <ScreenControl />
          <DisplayControl />
        </>
      }
      sheetScreen={<ScreenControl part="head" />}
      sheetKpi={scope ? <NetScope compact /> : undefined}
      sheetControls={
        <>
          <ScreenControl part="button" />
          <DisplayControl />
        </>
      }
      selected={focus !== null}
      selectionKey={focus}
      onClose={() => select(null)}
    />
  );
}

/** The headroom layer in the Control frame; it has no time panel. */
function HeadroomLayer() {
  useUrlSync({ openWithStation: false, tabs: true });
  const { focus, select, place } = useGrid();
  const scope = useHeadroomStrip();
  return (
    <ControlCanvas
      title="Scope bar, cell, headroom"
      page="headroom"
      map={<HeadroomMapRegion />}
      inspector={<InspectorFrame layer="headroom" controls={<HeadroomFunctionRegion />} onClose={() => select(null)} />}
      scopeBar={scope ? <HeadroomStrip /> : undefined}
      toolbar={
        <>
          <ResourceTypeControl />
          <ScreenControl />
          <SizeMarkControl />
        </>
      }
      sheetScreen={<ScreenControl part="head" />}
      sheetKpi={scope ? <HeadroomStrip compact /> : undefined}
      sheetControls={
        <>
          <ResourceTypeControl />
          <ScreenControl part="button" />
          <SizeMarkControl />
        </>
      }
      // A chosen municipality is a scope that is selected: it opens the drawer on its list of substations, as a station opens it on its card.
      selected={focus !== null || place !== null}
      selectionKey={`${focus ?? ""}|${place?.name ?? ""}`}
      onClose={() => select(null)}
    />
  );
}

/**
 * The one map route: `/map`, with the layer in the address (`?layer=headroom`, `net`, `pv` or `demand`; none means net flow). Headroom is one layer and the other three are net-flow's series,
 * so a change of layer is a change of address, and the rail and the toolbar's layer switch both read it. A layer change remounts the page, which reads the address afresh.
 */
export default function MapPage() {
  const [params] = useSearchParams();
  const layer = params.get("layer");
  return layer === "headroom" ? <HeadroomLayer key="headroom" /> : <NetFlowLayer key={layer ?? "net"} />;
}
