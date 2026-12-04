import { describe, expect, it } from "vitest";
import { ApiError } from "@/data/api";
import { exportFailure } from "./exportFailure";

describe("why a series export gave no file", () => {
  it("is not yet available when the route is not switched on", () => {
    expect(exportFailure(new ApiError(503, { code: "not-available", message: "x" }))).toEqual({
      kind: "not-available",
    });
  });
  it("carries the limit the route names when the request is too large", () => {
    expect(exportFailure(new ApiError(413, { code: "too-large", message: "x", limit: 40 }))).toEqual({
      kind: "too-large",
      limit: 40,
    });
  });
  it("does not invent a limit the route did not name", () => {
    expect(exportFailure(new ApiError(413, { code: "too-large", limit: "many" }))).toEqual({
      kind: "too-large",
      limit: undefined,
    });
  });
  it("says a refusal by the disclosure gate is not available, whatever the scope", () => {
    expect(exportFailure(new ApiError(403, { code: "refused", refusedBy: "audience" }))).toEqual({
      kind: "not-available",
    });
    expect(exportFailure(new ApiError(403, { code: "forbidden" }))).toEqual({ kind: "not-available" });
  });
  it("tells a 404 from a failure, because no file will come and a retry cannot help", () => {
    expect(exportFailure(new ApiError(404, { code: "not-found" }))).toEqual({ kind: "none" });
  });
  it("calls everything else a failure, including a network error and a 503 of another kind", () => {
    for (const e of [new ApiError(400, {}), new ApiError(503, { code: "unavailable" }), new TypeError("net")])
      expect(exportFailure(e)).toEqual({ kind: "failed" });
  });
});
