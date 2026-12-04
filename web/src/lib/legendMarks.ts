/**
 * Every mark kind each map can draw. A map builds one legend row per kind listed here (its row table is typed by this list), so a kind added without a row does not
 * compile, and a test walks this list against the rows the page shows.
 */
export const MAP_MARKS = {
  // "from-list" is listed only while stations sent from the grid are on the map (Show on map); "long-feeder" only while its layer is on (it is off by default).
  headroom: ["no-value", "long-feeder", "from-list"],
} as const;

export type HeadroomMark = (typeof MAP_MARKS.headroom)[number];
