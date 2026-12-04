import { describe, expect, it } from "vitest";
import { ApiError } from "@/data/api";
import { decodeUnits, scopeQuery } from "@/data/stationScope";
import { buildOf, encodeUnits, stationExportFailure } from "./stationExport";

describe("the unit mask", () => {
  it("sets bit i of byte i>>3, least significant first, as unpadded base64url", () => {
    // Units 0 and 9: byte 0 = 0b00000001, byte 1 = 0b00000010.
    expect(encodeUnits([0, 9], 16)).toBe("AQI");
    expect(encodeUnits([], 8)).toBe("AA");
  });
  it("round-trips any selection and ignores an index outside the bundle", () => {
    const pick = [0, 1, 7, 8, 63, 64, 1000, 5967];
    expect(decodeUnits(encodeUnits([...pick, 5968, -1], 5968))).toEqual(pick);
  });
  it("is 995 characters for every unit of the register, whatever the selection", () => {
    expect(
      encodeUnits(
        Array.from({ length: 5968 }, (_, i) => i),
        5968,
      ),
    ).toHaveLength(995);
    expect(encodeUnits([5967], 5968)).toHaveLength(995);
  });
  it("uses only characters a query string carries unescaped", () => {
    expect(
      encodeUnits(
        Array.from({ length: 5968 }, (_, i) => i),
        5968,
      ),
    ).toMatch(/^[A-Za-z0-9_-]+$/);
  });
});

describe("a scope as a query", () => {
  it("names exactly the parameters the route allows", () => {
    expect(scopeQuery({ scope: "area", area: "A" })).toEqual({ scope: "area", area: "A" });
    expect(scopeQuery({ scope: "station", key: "A/S1" })).toEqual({ scope: "station", key: "A/S1" });
    expect(scopeQuery({ scope: "list", units: "AQI", build: "abc" })).toEqual({
      scope: "list",
      units: "AQI",
      build: "abc",
    });
  });
  it("cuts the filters text to the route's 300 characters", () => {
    const q = scopeQuery({ scope: "list", units: "AQI", build: "abc", filters: "x".repeat(400) });
    expect(q.filters).toHaveLength(300);
  });
  it("takes the build from the end of the service-areas address", () => {
    expect(buildOf("/v1/service-areas/fixture1234")).toBe("fixture1234");
  });
});

describe("why a station export gave no file", () => {
  const err = (status: number, body: object) => new ApiError(status, body);
  it("reads the route's refusals", () => {
    expect(stationExportFailure(err(503, { code: "not-available" }))).toEqual({ kind: "not-available" });
    expect(stationExportFailure(err(413, { code: "too-large", limit: 6000 }))).toEqual({
      kind: "too-large",
      limit: 6000,
    });
    expect(stationExportFailure(err(413, { code: "too-large" }))).toEqual({ kind: "too-large", limit: undefined });
    expect(stationExportFailure(err(409, { code: "stale-build" }))).toEqual({ kind: "stale" });
    expect(stationExportFailure(err(404, { code: "not-found" }))).toEqual({ kind: "none" });
    expect(stationExportFailure(err(401, {}))).toEqual({ kind: "not-available" });
    expect(stationExportFailure(err(403, {}))).toEqual({ kind: "not-available" });
  });
  it("says only that it failed for anything else, including a network error", () => {
    expect(stationExportFailure(err(500, {}))).toEqual({ kind: "failed" });
    expect(stationExportFailure(new TypeError("fetch failed"))).toEqual({ kind: "failed" });
  });
});
