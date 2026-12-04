import { describe, expect, it } from "vitest";
import { SLOW_START_MS } from "./useSlowStart";

describe("the slow-start threshold", () => {
  it("is the spec's 20 s", () => {
    expect(SLOW_START_MS).toBe(20_000);
  });
});
