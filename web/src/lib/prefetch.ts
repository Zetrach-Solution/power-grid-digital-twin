/**
 * The map page is the one route loaded on demand: its libraries (the map and the layer drawing) are two thirds of the page's code, and the other pages do not need them. Calling the
 * loader more than once costs nothing (the import is cached), so the browser's idle time, a hover on the Map rail item and the route itself all share it.
 */
export const loadMapPage = () => import("@/pages/MapPage");

/** Starts loading what a route will need, if it needs anything; a failed load is left for the route to report when it is opened. */
export function prefetchRoute(path: string): void {
  if (path === "/map") void loadMapPage().catch(() => undefined);
}

/** Loads the map page once the browser is idle after the first paint, so a visit to the map that follows another page finds it ready. */
export function prefetchWhenIdle(): () => void {
  const run = () => prefetchRoute("/map");
  if (typeof window.requestIdleCallback === "function") {
    const id = window.requestIdleCallback(run, { timeout: 4000 });
    return () => window.cancelIdleCallback(id);
  }
  const id = window.setTimeout(run, 2000);
  return () => window.clearTimeout(id);
}
