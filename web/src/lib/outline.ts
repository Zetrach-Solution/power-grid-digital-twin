/** Below this zoom the service areas have no outline: about 6,000 of them, each a pixel or two wide, would draw only the line and hide the fill. */
export const OUTLINE_FROM_ZOOM = 6.5;
/** From this zoom on the outline has its full width. Between the two it fades in. */
export const OUTLINE_FULL_ZOOM = 8;

/** How much of the outline to draw at a zoom: 0 to 1, in tenths, so the map redraws a few times over a zoom and not on every frame. */
export function outlineAt(zoom: number): number {
  const f = (zoom - OUTLINE_FROM_ZOOM) / (OUTLINE_FULL_ZOOM - OUTLINE_FROM_ZOOM);
  return Math.round(Math.min(1, Math.max(0, f)) * 10) / 10;
}

/** The share of its full strength the no-value hatching is drawn at: about 40% at national zoom, full from the same zoom as the outline. */
export const hatchStrength = (share: number): number => 0.4 + 0.6 * share;
