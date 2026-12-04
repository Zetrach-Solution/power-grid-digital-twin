import { test as base, expect } from "@playwright/test";

// The dev server serves the app as separate modules, and on Windows the browser can fail one of those requests with net::ERR_NO_BUFFER_SPACE (the
// host's socket buffers ran out, not the app). The React plugin then has no preamble, the app never mounts, and the test reports an unrelated
// "element not found" after 5 s. Seen in the trace of a failed run: `/@react-refresh` failed with ERR_NO_BUFFER_SPACE, then the plugin threw
// "can't detect preamble". A page load that fails that way is loaded again, at most twice, and each retry is written to the test's annotations, so a
// host that does it often shows up instead of being absorbed. Any other failed request is left alone: it is the app's.
const HOST_FAULT = /ERR_NO_BUFFER_SPACE|ERR_INSUFFICIENT_RESOURCES/;

export const test = base.extend({
  page: async ({ page }, provide, info) => {
    let fault = false;
    page.on("requestfailed", (r) => {
      if (HOST_FAULT.test(r.failure()?.errorText ?? "")) fault = true;
    });
    page.on("pageerror", (e) => {
      if (/can't detect preamble/.test(e.message)) fault = true;
    });
    const goto = page.goto.bind(page);
    page.goto = async (url, options) => {
      for (let attempt = 0; ; attempt++) {
        fault = false;
        const response = await goto(url, options);
        // A request that fails after the load event still counts: give the module graph a moment to settle before deciding.
        // MapLibre 6's worker script is a request the browser reports as still open for the page's life, so a map page never reaches network idle. A map page is settled
        // when its map region is on the page (the module graph has loaded by then), so it waits for that and then for a short idle; any other page waits for idle, capped.
        const mapPage = /^\/(map|headroom)(\/|\?|$)/.test(new URL(page.url()).pathname + new URL(page.url()).search);
        if (mapPage)
          await page
            .getByTestId("map-region")
            .waitFor({ timeout: 10_000 })
            .catch(() => undefined);
        await page.waitForLoadState("networkidle", { timeout: mapPage ? 500 : 2000 }).catch(() => undefined);
        if (!fault || attempt >= 2) return response;
        info.annotations.push({ type: "host-network-retry", description: `${url} (attempt ${attempt + 2})` });
      }
    };
    await provide(page);
  },
});

export { expect };
export type { Page } from "@playwright/test";
