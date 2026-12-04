import { describe, expect, it } from "vitest";
import { atOrigin } from "./origin";

describe("atOrigin", () => {
  it("resolves a path against each origin the same build is served from", () => {
    expect(atOrigin("/basemap/japan.pmtiles", "https://one.example")).toBe("https://one.example/basemap/japan.pmtiles");
    expect(atOrigin("/basemap/japan.pmtiles", "http://127.0.0.1:18443")).toBe(
      "http://127.0.0.1:18443/basemap/japan.pmtiles",
    );
    expect(atOrigin("/auth/realms/pgdt", "https://two.example:8443")).toBe("https://two.example:8443/auth/realms/pgdt");
  });

  it("returns an absolute address as it is, with the origin ignored", () => {
    expect(atOrigin("https://idp.example/realms/x", "https://one.example")).toBe("https://idp.example/realms/x");
    expect(atOrigin("http://127.0.0.1:18970/basemap/a.pmtiles", "https://one.example")).toBe(
      "http://127.0.0.1:18970/basemap/a.pmtiles",
    );
  });
});
