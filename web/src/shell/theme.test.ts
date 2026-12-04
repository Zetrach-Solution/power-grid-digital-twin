import { describe, expect, it } from "vitest";
import { resolveTheme } from "./theme";

describe("the frame's theme", () => {
  it("is dark by default", () => {
    expect(resolveTheme(null)).toBe("dark");
    expect(resolveTheme(undefined)).toBe("dark");
  });

  it("is the member's choice when there is one", () => {
    expect(resolveTheme("dark")).toBe("dark");
    expect(resolveTheme("light")).toBe("light");
  });

  it("ignores a stored value that is not a theme", () => {
    expect(resolveTheme("sepia")).toBe("dark");
    expect(resolveTheme("")).toBe("dark");
  });
});
