import { describe, expect, it } from "vitest";
import { useSizeMark } from "./sizeMark";

describe("the size mark's state", () => {
  it("has no default: no size until the member types one", () => {
    expect(useSizeMark.getState().size).toBeNull();
  });
  it("is set and cleared by the member", () => {
    useSizeMark.getState().set(5);
    expect(useSizeMark.getState().size).toBe(5);
    useSizeMark.getState().set(null);
    expect(useSizeMark.getState().size).toBeNull();
  });
});
