import { afterEach, describe, expect, it, vi } from "vitest";

const loaded = vi.hoisted(() => ({ count: 0 }));
vi.mock("@/pages/MapPage", () => {
  loaded.count += 1;
  return { default: () => null };
});

describe("prefetch", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("loads nothing for a route that needs nothing, and the map page for /map", async () => {
    const { prefetchRoute } = await import("./prefetch");
    prefetchRoute("/data");
    prefetchRoute("/");
    await Promise.resolve();
    expect(loaded.count).toBe(0);
    prefetchRoute("/map");
    await vi.waitFor(() => expect(loaded.count).toBe(1));
  });

  it("waits for the browser's idle time, and can be cancelled", async () => {
    let task: (() => void) | undefined;
    const cancelled: number[] = [];
    vi.stubGlobal("window", {
      requestIdleCallback: (cb: () => void) => {
        task = cb;
        return 7;
      },
      cancelIdleCallback: (id: number) => cancelled.push(id),
    });
    const { prefetchWhenIdle } = await import("./prefetch");
    const before = loaded.count;
    const cancel = prefetchWhenIdle();
    expect(task).toBeDefined();
    expect(loaded.count).toBe(before);
    cancel();
    expect(cancelled).toEqual([7]);
  });

  it("falls back to a timer where there is no idle callback", async () => {
    const timers: number[] = [];
    vi.stubGlobal("window", {
      setTimeout: (_cb: () => void, ms: number) => {
        timers.push(ms);
        return 3;
      },
      clearTimeout: () => undefined,
    });
    const { prefetchWhenIdle } = await import("./prefetch");
    prefetchWhenIdle()();
    expect(timers).toEqual([2000]);
  });
});
