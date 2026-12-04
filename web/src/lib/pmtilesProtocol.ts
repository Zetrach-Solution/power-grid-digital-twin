import * as maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";

let registered = false;
/** The `pmtiles://` protocol, registered once for every map on the page (the basemap and the place names both read PMTiles files). */
export function ensurePmtilesProtocol(): void {
  if (registered) return;
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  registered = true;
}
