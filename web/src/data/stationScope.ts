import type { StationExportScope } from "./types";

/** The query a scope is sent as. Exactly the parameters the route allows; the filters text is printed in the file's header only and is cut to the route's 300 characters. */
export function scopeQuery(s: StationExportScope): Record<string, string> {
  if (s.scope === "list")
    return {
      scope: "list",
      units: s.units,
      build: s.build,
      ...(s.filters ? { filters: s.filters.slice(0, 300) } : {}),
    };
  if (s.scope === "area") return { scope: "area", area: s.area };
  return { scope: "station", key: s.key };
}

/** The unit indices a mask names (the inverse of the page's encoder; the fixture and the mock use it, the page does not). */
export function decodeUnits(mask: string): number[] {
  const bin = atob(mask.replace(/-/g, "+").replace(/_/g, "/"));
  const out: number[] = [];
  for (let b = 0; b < bin.length; b++)
    for (let k = 0; k < 8; k++) if (bin.charCodeAt(b) & (1 << k)) out.push(b * 8 + k);
  return out;
}
