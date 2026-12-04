import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { checkTopology } from "../src/lib/topology";
import { BUDGET } from "./budget";

// Measures the opening view and a scrub of the time cursor at production size, writes the numbers, and fails when the budget is exceeded.

interface Route {
  route: string;
  calls: number;
  wireBytes: number;
  rawBytes: number;
  /** The wire size of each call in order, so a cached repeat shows as a zero. */
  each: number[];
}
const routeOf = (path: string) =>
  path.replace(/\/stations\/[^/]+/, "/stations/{key}").replace(/\/service-areas\/[^/]+/, "/service-areas");
const pct = (a: number[], p: number) =>
  [...a].sort((x, y) => x - y)[Math.min(a.length - 1, Math.floor(p * (a.length - 1) + 0.5))] ?? 0;

async function measure(page: Page) {
  const routes = new Map<string, Route>();
  const pending: Promise<void>[] = [];
  page.on("response", (r) => {
    const url = new URL(r.url());
    if (url.port !== "18961") return;
    pending.push(
      (async () => {
        const sizes = await r.request().sizes();
        const key = routeOf(url.pathname);
        const e = routes.get(key) ?? { route: key, calls: 0, wireBytes: 0, rawBytes: 0, each: [] };
        e.calls++;
        e.each.push(sizes.responseBodySize);
        e.wireBytes += Math.max(0, sizes.responseBodySize); // a response taken from the cache reports no body size
        e.rawBytes += Number(r.headers()["x-raw-bytes"] ?? 0);
        routes.set(key, e);
      })(),
    );
  });
  await page.addInitScript(() => {
    const w = window as unknown as { __long: number; __ready?: number };
    w.__long = 0;
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) if (!w.__ready) w.__long += Math.max(0, e.duration - 50);
    }).observe({ entryTypes: ["longtask"] });
  });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  const heap = async () => {
    const m = (await cdp.send("Performance.getMetrics")).metrics;
    return (m.find((x) => x.name === "JSHeapUsedSize")?.value ?? 0) / 1e6;
  };

  await page.goto("/map?lang=en", { waitUntil: "commit" });
  await page.waitForFunction(
    () => {
      const el = document.querySelector('[data-testid="map-region"]');
      const ok = !!el && !!el.getAttribute("data-frame-mean") && !!el.getAttribute("data-selected");
      const w = window as unknown as { __ready?: number };
      if (ok && !w.__ready) w.__ready = performance.now();
      return ok;
    },
    null,
    { polling: "raf", timeout: 180_000 },
  );
  // Two more frames so the polygons are on the screen.
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const open = await page.evaluate(() => {
    const w = window as unknown as { __ready: number; __long: number };
    return {
      mapReadyMs: w.__ready,
      firstContentfulPaintMs: performance.getEntriesByName("first-contentful-paint")[0]?.startTime ?? -1,
      totalBlockingMs: w.__long,
    };
  });
  const heapOpen = await heap();
  await Promise.all(pending);
  const openRoutes = new Map([...routes].map(([k, v]) => [k, { ...v }]));

  // Sequential steps: move the cursor and wait for the map to show the new hour.
  const steps = await page.evaluate(async () => {
    const slider = document.querySelector('[data-testid="cursor-slider"]') as HTMLInputElement;
    const region = document.querySelector('[data-testid="map-region"]') as HTMLElement;
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    const out: number[] = [];
    let hour = 4100;
    for (let k = 0; k < 80; k++) {
      hour += 7;
      const before = region.getAttribute("data-frame-mean");
      const t = performance.now();
      set.call(slider, String(hour));
      slider.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise<void>((resolve) => {
        const check = () => {
          if (region.getAttribute("data-frame-mean") !== before || performance.now() - t > 5000) resolve();
          else requestAnimationFrame(check);
        };
        check();
      });
      out.push(performance.now() - t);
    }
    return out;
  });
  // Burst: move the cursor every 33 ms and record the interval between animation frames.
  const intervals = await page.evaluate(async () => {
    const slider = document.querySelector('[data-testid="cursor-slider"]') as HTMLInputElement;
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    const deltas: number[] = [];
    let last = performance.now();
    let on = true;
    const tick = () => {
      const now = performance.now();
      deltas.push(now - last);
      last = now;
      if (on) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
    for (let k = 0; k < 90; k++) {
      set.call(slider, String(5000 + k * 3));
      slider.dispatchEvent(new Event("input", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 33));
    }
    on = false;
    return deltas;
  });
  await page.waitForTimeout(1500);
  const heapScrub = await heap();
  await Promise.all(pending);

  // The geometry as served: it must still tile the area, with no gap and no overlap along any shared edge.
  const served = (await (await page.request.get("http://127.0.0.1:18961/v1/service-areas/scale")).json()) as {
    features: { geometry: { coordinates: number[][][] } }[];
  };
  const topology = checkTopology(served.features.map((f) => f.geometry.coordinates[0]!));

  // A repeat visit: the geometry is immutable and cached, so it should cost nothing on the wire.
  await Promise.all(pending);
  const before = [...routes.values()].reduce((s, r) => s + r.wireBytes, 0);
  const geoBefore = routes.get("/v1/service-areas")?.wireBytes ?? 0;
  await page.reload({ waitUntil: "commit" });
  await page.waitForFunction(
    () => {
      const el = document.querySelector('[data-testid="map-region"]');
      return !!el && !!el.getAttribute("data-frame-mean") && !!el.getAttribute("data-selected");
    },
    null,
    { polling: "raf", timeout: 180_000 },
  );
  await page.waitForTimeout(500);
  await Promise.all(pending);
  const repeatLoadGzipBytes = [...routes.values()].reduce((s, r) => s + r.wireBytes, 0) - before;
  const repeatServiceAreasBytes = (routes.get("/v1/service-areas")?.wireBytes ?? 0) - geoBefore;

  const all = [...routes.values()];
  const perCall = (name: string) => {
    const r = all.find((x) => x.route === name);
    return r ? r.wireBytes / r.calls : 0;
  };
  return {
    open,
    heapOpenMb: heapOpen,
    heapScrubMb: heapScrub,
    stepLatencyMs: { p50: pct(steps, 0.5), p95: pct(steps, 0.95), max: Math.max(...steps) },
    frameIntervalMs: {
      p50: pct(intervals, 0.5),
      p95: pct(intervals, 0.95),
      max: Math.max(...intervals),
      frames: intervals.length,
    },
    routes: all,
    firstLoadGzipBytes: [...openRoutes.values()].reduce((s, r) => s + r.wireBytes, 0),
    // The bundle and the geometry are taken from the first call; the reload that follows must cost nothing for the geometry (its size is reported as not positive).
    bundleGzipBytes: all.find((r) => r.route === "/v1/bundle")?.each[0] ?? 0,
    serviceAreasGzipBytes: all.find((r) => r.route === "/v1/service-areas")?.each[0] ?? 0,
    areaFrameGzipBytes: perCall("/v1/areas/frame"),
    repeatLoadGzipBytes,
    repeatServiceAreasBytes,
    topology,
    frameGzipBytes: perCall("/v1/frames"),
    yearGzipBytes: perCall("/v1/stations/{key}/series"),
  };
}

test("production-size view: measure, record, and stay inside the budget", async ({ page }) => {
  const m = await measure(page);
  const dir = process.env.SCALE_OUT_DIR ?? "scale-results";
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, `${process.env.SCALE_POLYGONS ?? "simple"}.json`), JSON.stringify(m, null, 1));
  console.log(
    JSON.stringify(
      { ...m, routes: m.routes.map((r) => `${r.route} x${r.calls} wire ${r.wireBytes} raw ${r.rawBytes}`) },
      null,
      1,
    ),
  );

  expect.soft(m.bundleGzipBytes, "bundle bytes on the wire").toBeLessThanOrEqual(BUDGET.bundleGzipBytes);
  expect.soft(m.serviceAreasGzipBytes, "service areas on the wire").toBeLessThanOrEqual(BUDGET.serviceAreasGzipBytes);
  expect.soft(m.areaFrameGzipBytes, "one area frame on the wire").toBeLessThanOrEqual(BUDGET.areaFrameGzipBytes);
  expect.soft(m.repeatLoadGzipBytes, "a repeat visit on the wire").toBeLessThanOrEqual(BUDGET.repeatLoadGzipBytes);
  expect.soft(m.repeatServiceAreasBytes, "the service areas on a repeat visit").toBe(0);
  expect.soft(m.topology.ok, `the served geometry has gaps or overlaps: ${JSON.stringify(m.topology)}`).toBe(true);
  expect
    .soft(m.topology.pairedShare, "share of edges shared with a neighbour")
    .toBeGreaterThanOrEqual(BUDGET.pairedShareMin);
  expect.soft(m.frameGzipBytes, "one frame on the wire").toBeLessThanOrEqual(BUDGET.frameGzipBytes);
  expect.soft(m.yearGzipBytes, "one station year on the wire").toBeLessThanOrEqual(BUDGET.yearGzipBytes);
  expect.soft(m.firstLoadGzipBytes, "first load on the wire").toBeLessThanOrEqual(BUDGET.firstLoadGzipBytes);
  expect
    .soft(m.open.firstContentfulPaintMs, "first contentful paint")
    .toBeLessThanOrEqual(BUDGET.firstContentfulPaintMs);
  expect.soft(m.open.mapReadyMs, "map ready").toBeLessThanOrEqual(BUDGET.mapReadyMs);
  expect.soft(m.open.totalBlockingMs, "total blocking time").toBeLessThanOrEqual(BUDGET.totalBlockingMs);
  expect.soft(m.stepLatencyMs.p95, "cursor step latency p95").toBeLessThanOrEqual(BUDGET.stepLatencyP95Ms);
  expect
    .soft(m.frameIntervalMs.p95, "frame interval p95 while scrubbing")
    .toBeLessThanOrEqual(BUDGET.frameIntervalP95Ms);
  expect.soft(m.heapScrubMb, "JS heap after scrubbing").toBeLessThanOrEqual(BUDGET.heapMb);
});
