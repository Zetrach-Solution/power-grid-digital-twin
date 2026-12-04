import { ApiError } from "@/data/api";

/**
 * Why a series export gave no file, in the terms the page has words for. The route answers 503 with code `not-available` until the deployment has switched the export on, 413 with
 * `too-large` and the station limit in the body, and 403 when the disclosure gate refuses, which says only that the download is not available. A 404 (no such substation, or none
 * with a series) is `none`: no file will ever come, so the page offers no retry. Anything else (a bad request, a network failure) is `failed`, which says no file was made and
 * offers a retry; the page never names the station or the rule that refused it.
 */
export type ExportFailure =
  { kind: "not-available" } | { kind: "too-large"; limit: number | undefined } | { kind: "none" } | { kind: "failed" };

export function exportFailure(err: unknown): ExportFailure {
  if (!(err instanceof ApiError)) return { kind: "failed" };
  const body = (err.body ?? {}) as { code?: unknown; limit?: unknown };
  if (err.status === 503 && body.code === "not-available") return { kind: "not-available" };
  if (err.status === 413 && body.code === "too-large")
    return { kind: "too-large", limit: typeof body.limit === "number" && body.limit > 0 ? body.limit : undefined };
  if (err.status === 403) return { kind: "not-available" };
  if (err.status === 404) return { kind: "none" };
  return { kind: "failed" };
}
