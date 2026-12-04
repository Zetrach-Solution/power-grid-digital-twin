import { describe, expect, it } from "vitest";
import { resolveKn } from "./kn";

const kn = { stations: { headline: 5968 }, tiers: { total: { A: 1278 } } };

describe("resolveKn", () => {
  it("reads a figure by its path and formats it for the locale", () => {
    expect(resolveKn("Of {kn:stations.headline} substations", kn, "en")).toBe("Of 5,968 substations");
  });
  it("resolves several figures in one row", () => {
    expect(resolveKn("{kn:stations.headline} / {kn:tiers.total.A}", kn, "en")).toBe("5,968 / 1,278");
  });
  it("leaves a missing figure visible rather than inventing one", () => {
    expect(resolveKn("{kn:nope.nothing}", kn, "en")).toBe("[missing key number: nope.nothing]");
    expect(resolveKn("{kn:stations}", kn, "en")).toBe("[missing key number: stations]");
  });
  it("does not touch other placeholders", () => {
    expect(resolveKn("Hour {hh}", kn, "en")).toBe("Hour {hh}");
  });
});
