import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useToolbarBox } from "@/state/toolbarBox";

/** What the frame puts in the map's toolbar, handed to the map so that the bar sits over the map's own top left (below the finding strip), not over the strip. */
export const ToolbarContext = createContext<ReactNode>(null);

/** The element under the bar where a mark's strip (its count line and caveat) is drawn: as wide as the bar, so it stays inside the map and wraps its text rather than running past it. Null outside a toolbar. */
export const StripContext = createContext<HTMLElement | null>(null);

/** The toolbar bar (spec section 5): one bar at the map's top left; with no control served it is not drawn. */
export function MapToolbarSlot() {
  const toolbar = useContext(ToolbarContext);
  const [strip, setStrip] = useState<HTMLElement | null>(null);
  const bar = useRef<HTMLDivElement | null>(null);
  const setBox = useToolbarBox((s) => s.set);
  useEffect(() => {
    const b = bar.current;
    if (!b || !strip) return;
    // The bar's lower edge, and the strip's under it while one is drawn: what the map places below the toolbar clears both.
    const read = () =>
      setBox({
        bottom: b.offsetTop + b.offsetHeight + (strip.offsetHeight > 0 ? strip.offsetHeight + 4 : 0),
        width: b.offsetWidth,
      });
    const watch = new ResizeObserver(read);
    watch.observe(b);
    watch.observe(strip);
    read();
    return () => {
      watch.disconnect();
      setBox({ bottom: 0, width: 0 });
    };
  }, [strip, setBox, toolbar]);
  if (!toolbar) return null;
  return (
    <div
      ref={bar}
      className="absolute left-2 top-2 z-10 flex min-h-11 has-[[aria-expanded=true]]:z-[21] max-w-[calc(100%-1rem)] items-center gap-1 rounded-ctl border border-line bg-surface px-1 shadow-float empty:hidden"
      data-testid="map-toolbar"
    >
      <StripContext.Provider value={strip}>{toolbar}</StripContext.Provider>
      <div
        ref={setStrip}
        className="absolute -left-px -right-px top-full mt-1 empty:hidden"
        data-testid="map-toolbar-strip"
      />
    </div>
  );
}

/**
 * A mark's strip, drawn in the toolbar's strip slot where there is one. Without a toolbar (the phone sheet's controls) it sits in the flow under its own control, so the screen's tag and a
 * mark's statement each keep their own place one under the other: hung over the sheet at the same anchor, the later one covered the earlier and the control below.
 */
export const strip = (slot: HTMLElement | null, node: ReactNode): ReactNode =>
  slot ? createPortal(node, slot) : <div className="mt-1 w-[min(36rem,calc(100vw-1.5rem))]">{node}</div>;
