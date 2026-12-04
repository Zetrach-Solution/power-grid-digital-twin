/**
 * The national opening on a canvas too short for the whole country at the lowest zoom the basemap draws (3). The extent is then taller than the canvas, and centring it crops both ends (the tip of
 * Hokkaido and Okinawa's islands). Past a fifth of the extent's height the frame is anchored north instead: Hokkaido is whole, and the crop falls on the south end.
 */
export const OVERFLOW_LIMIT = 0.2;
/** The margin above the extent when it is anchored north: the stations' dots are a few pixels across. */
export const ANCHOR_MARGIN = 4;

const yOf = (lat: number, world: number) =>
  (0.5 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / (2 * Math.PI)) * world;
const latOf = (y: number, world: number) =>
  (2 * Math.atan(Math.exp((0.5 - y / world) * 2 * Math.PI)) - Math.PI / 2) * (180 / Math.PI);

/** The centre latitude that puts the extent's north edge `ANCHOR_MARGIN` from the top of the canvas at `zoom`, and how much of the extent's height lies outside the canvas then; null where the extent
 *  overflows by a fifth or less (the usual fit, centred, is used) or fits. */
export function northAnchor(
  bounds: [number, number, number, number],
  canvasHeight: number,
  pad: { top: number; bottom: number },
  zoom: number,
): { lat: number; overflow: number } | null {
  const world = 512 * 2 ** zoom;
  const needed = yOf(bounds[1], world) - yOf(bounds[3], world);
  const overflow = (needed - (canvasHeight - pad.top - pad.bottom)) / needed;
  if (overflow <= OVERFLOW_LIMIT) return null;
  const lat = latOf(yOf(bounds[3], world) + canvasHeight / 2 - ANCHOR_MARGIN, world);
  return { lat, overflow: (needed - (canvasHeight - ANCHOR_MARGIN)) / needed };
}
