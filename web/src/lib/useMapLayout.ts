import { useContext, useEffect, useState } from "react";
import { ToolbarContext } from "@/shell/ToolbarSlot";
import { useToolbarBox } from "@/state/toolbarBox";

/** The search box's width beside the toolbar (w-96), with the 8 px edges and the 8 px gap: beside the toolbar it needs the toolbar's measured width plus this. */
export const SEARCH_BESIDE = 384 + 24;

/**
 * What the map's own size decides, not the viewport (the side columns take a different share at every width). Under 560 px of map the search sits under the legend, never
 * beside it (where the map holds the toolbar, when the toolbar's measured width plus the search's own would not fit), and the legend is a chip so that it is one control tall. The legend is a chip too where the map is under 340 px tall or the screen is under 960 px wide,
 * and the map's notes fold into it.
 * Attach `ref` to the element the map fills; until it has been measured the wide layout is assumed.
 */
export function useMapLayout() {
  const [el, ref] = useState<HTMLElement | null>(null);
  const hasToolbar = useContext(ToolbarContext) !== null;
  const toolbarWidth = useToolbarBox((s) => s.width);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  useEffect(() => {
    if (!el) return;
    const read = () =>
      setSize((s) =>
        s && s.w === el.clientWidth && s.h === el.clientHeight ? s : { w: el.clientWidth, h: el.clientHeight },
      );
    const watch = new ResizeObserver(read);
    watch.observe(el);
    read();
    return () => watch.disconnect();
  }, [el]);
  return {
    ref,
    width: size?.w ?? 0,
    height: size?.h ?? 0,
    stackSearch: size !== null && size.w < (hasToolbar ? Math.max(560, toolbarWidth + SEARCH_BESIDE) : 560),
    // The screen's width by a media query, as the CSS reads it, not the rounded `innerWidth` (band.ts).
    chip: (size !== null && (size.h < 340 || size.w < 560)) || !window.matchMedia("(min-width: 960px)").matches,
  };
}
