import { describe, expect, it } from "vitest";
import { MW, withMW } from "./units";

describe("the shared unit formatter", () => {
  it("writes a value and its unit the same way in both languages", () => {
    expect(withMW(19.84, "en")).toBe("19.8 MW");
    expect(withMW(19.84, "ja")).toBe("19.8 MW");
    expect(withMW(1234.5, "en")).toBe("1,234.5 MW");
    expect(withMW(30, "en", 0)).toBe("30 MW");
    expect(MW).toBe("MW");
  });
});
