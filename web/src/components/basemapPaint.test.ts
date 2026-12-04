import { describe, expect, it } from "vitest";
import { BASEMAP_PAINT } from "./MapView";

// The basemap's labels are the raster's own; its contrast is set here (issue 1291). The tile is drawn opaque (no blending with the background colour) with raised contrast.
describe("the basemap's paint", () => {
  it("is opaque and has more contrast than the tile's own", () => {
    expect(BASEMAP_PAINT["raster-opacity"]).toBe(1);
    expect(BASEMAP_PAINT["raster-contrast"]).toBeGreaterThan(0);
    expect(BASEMAP_PAINT["raster-contrast"]).toBeLessThanOrEqual(1);
  });
});
