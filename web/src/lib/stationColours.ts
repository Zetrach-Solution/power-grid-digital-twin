/**
 * One colour per selected station, the same wherever the station is drawn: its ring on the map, its swatch in the inspector and its line in the time dock (Zetrach-Solution/power-grid-dt-history#1805, the Designer's proposal
 * section 3). A station takes the series token of its place in the selection, in the order stations were added. The order is the dark theme's: series-5, series-4 and series-3 first; series-1 is
 * too dark on the dark surface, and series-2 and series-6 read as the positive end of the net-flow scale or the accent, so they come late, and the near-black series-9 last. From the eleventh
 * station the order starts again.
 */
export const STATION_SERIES = [5, 4, 3, 10, 7, 8, 1, 2, 6, 9] as const;

/** The CSS custom property of the station at this place in the selection, such as `--series-5`. */
export const stationToken = (place: number): string =>
  `--series-${STATION_SERIES[((place % STATION_SERIES.length) + STATION_SERIES.length) % STATION_SERIES.length]}`;

/** The same colour as a CSS colour for a swatch. */
export const stationCss = (place: number): string => `hsl(var(${stationToken(place)}))`;
