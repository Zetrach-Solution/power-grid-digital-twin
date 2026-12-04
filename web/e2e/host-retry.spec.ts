import { expect, test } from "./base";

// The failure seen in a failed run's trace: the dev server's `/@react-refresh` request fails, the React plugin throws "can't detect preamble" and the
// app never mounts. base.ts loads the page again, once per fault and at most twice, and records it. Here the first request for it is aborted.
test("a page load that loses /@react-refresh is loaded again and the retry is recorded", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the load is the same at every width");
  let aborted = 0;
  await page.route("**/@react-refresh", (route) => (aborted++ === 0 ? route.abort("failed") : route.continue()));
  await page.goto("/?lang=en");
  await expect(page.getByTestId("overview")).toBeVisible();
  expect(aborted).toBeGreaterThan(1);
  expect(info.annotations.map((a) => a.type)).toContain("host-network-retry");
});

test("an app error that is not the host's is not retried", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the load is the same at every width");
  await page.goto("/?lang=en");
  await expect(page.getByTestId("overview")).toBeVisible();
  expect(info.annotations.map((a) => a.type)).not.toContain("host-network-retry");
});
