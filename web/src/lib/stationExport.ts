import { ApiError } from "@/data/api";

/**
 * The unit mask of a list export: bit i of byte i>>3 (least significant first) marks unit i of the bundle, written as unpadded base64url. Five thousand units fit in under a thousand characters whatever the selection.
 */
export function encodeUnits(indices: Iterable<number>, count: number): string {
  const bytes = new Uint8Array(Math.ceil(count / 8));
  for (const i of indices) if (i >= 0 && i < count) bytes[i >> 3]! |= 1 << (i & 7);
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** The build hash a list request names: the last path segment of the service-areas address the bundle gave. */
export const buildOf = (serviceAreasHref: string) => serviceAreasHref.split(/[/?=]/).filter(Boolean).pop() ?? "";

/**
 * Whether the build has switched the export on, from the limits it serves with the bundle. A build that serves no `exportLimits` at all is treated like a null limit: not available,
 * and no request is made (an older API, or a copy that arrives before the routes do). The hourly series of one area also needs the route's own count for that area.
 */
export function exportSwitchedOff(
  limits: { series: number | null; list: number | null } | undefined,
  content: "list" | "series",
  areaCount: "area-without-count" | "other",
): boolean {
  if (limits === undefined) return true;
  if (content === "series") return limits.series === null || areaCount === "area-without-count";
  return limits.list === null;
}

/** Why a station export gave no file, in the terms the panel has words for. A stale build is not a failure the person can act on: the caller reloads the bundle and retries once. */
export type StationExportFailure =
  | { kind: "not-available" }
  | { kind: "too-large"; limit: number | undefined }
  | { kind: "stale" }
  | { kind: "none" }
  | { kind: "failed" };

export function stationExportFailure(err: unknown): StationExportFailure {
  if (!(err instanceof ApiError)) return { kind: "failed" };
  const body = (err.body ?? {}) as { code?: unknown; limit?: unknown };
  if (err.status === 503 && body.code === "not-available") return { kind: "not-available" };
  if (err.status === 413 && body.code === "too-large")
    return { kind: "too-large", limit: typeof body.limit === "number" && body.limit > 0 ? body.limit : undefined };
  if (err.status === 409 && body.code === "stale-build") return { kind: "stale" };
  if (err.status === 401 || err.status === 403) return { kind: "not-available" };
  if (err.status === 404) return { kind: "none" };
  return { kind: "failed" };
}
