import { useEffect, useRef } from "react";
import { useLocation, useNavigationType, useSearchParams } from "react-router-dom";
import { useShallow } from "zustand/react/shallow";
import { useBundle } from "@/data/hooks";
import { useGrid } from "./store";
import { canonical, fromParams, fromParamsFull, onlyCursorDiffers, toParams } from "./url";

/**
 * Keeps the store and the address in step for an analysis module: the URL wins over the opening finding on first load, the shareable state is
 * written back as it changes, and Back and Forward restore the previous view. `tabs` is set by the headroom page only: its inspector tab is part of its address, and no other page's.
 */
export function useUrlSync({
  openWithStation = true,
  tabs = false,
}: { openWithStation?: boolean; tabs?: boolean } = {}) {
  const bundle = useBundle();
  const seed = useGrid((s) => s.seed);
  const hydrate = useGrid((s) => s.hydrate);
  const seeded = useGrid((s) => s.seeded);
  const [params, setParams] = useSearchParams();

  // The URL wins over the opening finding: read it once, before the bundle arrives and seeds the first view.
  const hydrated = useRef(false);
  useEffect(() => {
    if (hydrated.current) return;
    hydrated.current = true;
    const fromUrl = fromParams(params, { tabs });
    if (Object.keys(fromUrl).length > 0) hydrate(fromUrl);
  }, [params, hydrate, tabs]);

  // The shareable state is written back to the URL, so a view can be copied and reopened.
  const shared = useGrid(
    useShallow((s) => ({
      areas: s.areas,
      stations: s.stations,
      focus: s.focus,
      cursor: s.cursor,
      timeWindow: s.timeWindow,
      series: s.series,
      direction: s.direction,
      technology: s.technology,
      ...(tabs ? { tab: s.tab } : {}),
    })),
  );
  // Back and forward arrive as a POP navigation: the store follows that URL, and nothing is written back for it.
  const location = useLocation();
  const navType = useNavigationType();
  const handled = useRef(location.key);
  useEffect(() => {
    if (!seeded) return;
    if (navType === "POP" && location.key !== handled.current) {
      handled.current = location.key;
      hydrate(fromParamsFull(params, { tabs }));
      return;
    }
    const next = toParams(shared, params, { tabs });
    if (canonical(next) === canonical(params)) return;
    // Moving the cursor replaces the history entry; every other change adds one, so Back returns to the previous view.
    setParams(next, { replace: onlyCursorDiffers(next, params) });
  }, [seeded, shared, params, setParams, hydrate, navType, location.key, tabs]);

  useEffect(() => {
    const o = bundle.data?.opening;
    if (o) seed(o.station.hour, o.station.unitKey, openWithStation);
  }, [bundle.data, seed, openWithStation]);
}
