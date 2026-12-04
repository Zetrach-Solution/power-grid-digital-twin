// The performance budget for the production-size view (5,968 service-area polygons, 8,760 hours, three series per station), measured on the
// development machine with the GPU flags, over the loopback address. A change that exceeds one of these fails e2e-scale/scale.spec.ts.
// The reasons for each number are in PGDT_state/product_engineer/scale_rehearsal.md.
export const BUDGET = {
  /** Bytes on the wire (gzip) for the opening call that carries the units, with no geometry. */
  bundleGzipBytes: 400_000,
  /** Bytes on the wire (gzip) for the service areas, a separate, immutable, cached resource. */
  serviceAreasGzipBytes: 1_000_000,
  /** Bytes on the wire (gzip) for one area frame (a value and a count per area). */
  areaFrameGzipBytes: 2_000,
  /** Everything a repeat visit fetches (the geometry comes from the cache), gzip. */
  repeatLoadGzipBytes: 600_000,
  /** The share of polygon edges that a neighbour runs the other way; a tessellation of the area is mostly stitched together. */
  pairedShareMin: 0.9,
  /** Bytes on the wire (gzip) for one map frame (a value per unit). */
  frameGzipBytes: 20_000,
  /** Bytes on the wire (gzip) for one station's year (three series). */
  yearGzipBytes: 60_000,
  /** Everything the opening view fetches, gzip, API only. */
  firstLoadGzipBytes: 2_000_000,
  /** Milliseconds from navigation start. */
  firstContentfulPaintMs: 1_000,
  mapReadyMs: 1_500,
  totalBlockingMs: 200,
  /** Milliseconds from moving the time cursor to the map showing the new hour, 95th percentile over sequential steps. */
  stepLatencyP95Ms: 100,
  /** Milliseconds between animation frames while the cursor is moved every 33 ms, 95th percentile. */
  frameIntervalP95Ms: 50,
  /** JavaScript heap after the scrub, megabytes. */
  heapMb: 300,
} as const;
