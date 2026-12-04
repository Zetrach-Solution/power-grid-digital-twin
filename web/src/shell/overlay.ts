import type { ReactNode } from "react";
import type { Datum } from "./contract";

/**
 * A view's popover, menu or tooltip. A view cannot draw outside its slot's body (the body is contained, which is what keeps a hostile view off the frame), so it asks the frame
 * for an overlay: content, a name, and the element it opens from. The frame draws it in a portal, clamped to the viewport, closes it on Escape or an outside click, and returns
 * focus to the anchor. An overlay may cover the map and other slots' bodies, never a furniture line (the frame keeps every furniture line above it).
 */
export interface OverlayRequest {
  /** Stable per overlay, so a second request from the same control replaces the first. */
  id: string;
  /** A tooltip takes no focus and closes when the pointer leaves; a popover takes focus, closes on Escape and returns focus to the anchor. */
  kind: "tooltip" | "popover";
  /** The element it opens from: its box places the overlay, and the overlay closes if it leaves the page. */
  anchor: HTMLElement;
  /** Where it prefers to sit relative to the anchor. The frame flips it when it would leave the viewport. */
  side: "bottom" | "top" | "right" | "left";
  /** How it lines up with the anchor along the other axis. */
  align?: "start" | "center" | "end";
  /** A size limit, or the content's own size. */
  size?: { maxWidth: number; maxHeight: number } | "content";
  /** Its accessible name: served copy, never typed. */
  label: string;
  content: ReactNode;
  /** The figures the content shows, each with its basis, grain and denominator. One without them is not drawn: the overlay shows the slot's empty state instead of the content, as the body does.
   * The requesting view declares these, whereas for a slot body the shell supplies the data. The overlay conformance (conformance.ts) fails a view whose overlay prints a figure and
   * declares none, or whose rendering it cannot read. Before the first overlay that draws a figure, its figures should come from the shell's data (references to datum ids in the
   * slot's data, resolved and checked by the frame); until then a view that registers an overlay with a figure is read as a claims-class view. */
  datums?: readonly Partial<Datum<unknown>>[];
}

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

const GAP = 8;
const MARGIN = 8;

/**
 * The top-left of an overlay of `size` opened from `anchor` inside a viewport of `viewport`: on the preferred side if it fits there, else on the opposite side if it fits,
 * else where it overflows least; then slid along the other axis, and clamped so it stays 8 px inside the viewport. A box larger than the viewport is pinned to the margin.
 */
export function placeOverlay(
  anchor: Box,
  size: { width: number; height: number },
  viewport: { width: number; height: number },
  side: OverlayRequest["side"],
  align: NonNullable<OverlayRequest["align"]> = "start",
): { left: number; top: number } {
  const fits = {
    bottom: anchor.top + anchor.height + GAP + size.height <= viewport.height - MARGIN,
    top: anchor.top - GAP - size.height >= MARGIN,
    right: anchor.left + anchor.width + GAP + size.width <= viewport.width - MARGIN,
    left: anchor.left - GAP - size.width >= MARGIN,
  };
  const opposite = { bottom: "top", top: "bottom", right: "left", left: "right" } as const;
  const chosen = fits[side] ? side : fits[opposite[side]] ? opposite[side] : side;
  let left: number;
  let top: number;
  if (chosen === "bottom" || chosen === "top") {
    top = chosen === "bottom" ? anchor.top + anchor.height + GAP : anchor.top - GAP - size.height;
    left =
      align === "start"
        ? anchor.left
        : align === "end"
          ? anchor.left + anchor.width - size.width
          : anchor.left + (anchor.width - size.width) / 2;
  } else {
    left = chosen === "right" ? anchor.left + anchor.width + GAP : anchor.left - GAP - size.width;
    top =
      align === "start"
        ? anchor.top
        : align === "end"
          ? anchor.top + anchor.height - size.height
          : anchor.top + (anchor.height - size.height) / 2;
  }
  const clamp = (v: number, extent: number, available: number) =>
    Math.max(MARGIN, Math.min(v, available - MARGIN - extent));
  return { left: clamp(left, size.width, viewport.width), top: clamp(top, size.height, viewport.height) };
}
