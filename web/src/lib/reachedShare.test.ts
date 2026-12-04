import { describe, expect, it } from "vitest";
import { createFixtureData } from "@/data/fixture";
import { reachedShare } from "@/lib/reachedShare";

describe("reachedShare", () => {
  it("reads the share of hours from the key numbers as served", async () => {
    const served = (await createFixtureData("member").getKeyNumbers()) as { headroom: { share_of_hours: number } };
    expect(reachedShare(served)).toBe(served.headroom.share_of_hours);
  });
  it("is absent, not a default, until the build publishes it", () => {
    expect(reachedShare(undefined)).toBeUndefined();
    expect(reachedShare({})).toBeUndefined();
    expect(reachedShare({ headroom: { share_of_hours: "published" } })).toBeUndefined();
  });
});
