import { useLayoutEffect, useState } from "react";

/** The margin a popover keeps from the bottom of the room it is drawn in (the Designer, Zetrach-Solution/power-grid-dt-history#1551's walk). */
export const WINDOW_MARGIN = 16;

/**
 * Where a popover's room ends: the window's bottom, or higher where an ancestor clips what overflows it. On a tablet the screen's popover is drawn inside the map's region, which clips
 * at its own bottom, above the time panel; a popover capped at the window there would still be cut off by the region.
 */
export function roomBottom(el: HTMLElement): number {
  let bottom = window.innerHeight;
  for (let a = el.parentElement; a; a = a.parentElement) {
    const s = getComputedStyle(a);
    if (s.overflowY !== "visible" || s.overflowX !== "visible")
      bottom = Math.min(bottom, a.getBoundingClientRect().bottom);
  }
  return bottom;
}

/**
 * The most an open popover may be tall: from its own top to the bottom of its room (roomBottom), less the margin, so its bottom is always in view. It is measured where the popover is
 * drawn, before paint, and again whenever the window is resized. Returns the ref to put on the popover and the cap, null while `on` is false.
 */
export function useWindowCap(on: boolean): [(el: HTMLElement | null) => void, number | null] {
  const [el, setEl] = useState<HTMLElement | null>(null);
  const [cap, setCap] = useState<number | null>(null);
  useLayoutEffect(() => {
    if (!on || !el) return;
    const measure = () =>
      setCap(Math.max(0, Math.floor(roomBottom(el) - el.getBoundingClientRect().top - WINDOW_MARGIN)));
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [el, on]);
  return [setEl, on ? cap : null];
}
