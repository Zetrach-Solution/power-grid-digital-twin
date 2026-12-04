// The three development servers the end-to-end run starts, by origin. A machine with several CI runners can start two runs at once, so a run may move all three with
// PGDT_E2E_PORT (the first server's port; the other two keep their places at +1 and +3). Unset, they are 18950, 18951 and 18953, as on a workstation.
const base = Number(process.env.PGDT_E2E_PORT || 18950);
if (!Number.isInteger(base) || base < 1024 || base > 65532)
  throw new Error(`PGDT_E2E_PORT is not a usable port: ${process.env.PGDT_E2E_PORT}`);

export const PORTS = { plain: base, raster: base + 1, vector: base + 3 } as const;

/** The build with no basemap, the default for every test. */
export const PLAIN = `http://127.0.0.1:${PORTS.plain}`;
/** The build whose raster basemap points back at itself (the test answers its tiles): where the map's credit is drawn. */
export const RASTER = `http://127.0.0.1:${PORTS.raster}`;
/** The build with the self-hosted vector basemap named. */
export const VECTOR = `http://127.0.0.1:${PORTS.vector}`;
