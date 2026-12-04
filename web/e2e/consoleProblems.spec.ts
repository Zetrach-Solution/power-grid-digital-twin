import { expect, test } from "./base";
import { collectProblems, isHmrSocketLine } from "./consoleProblems";

const HMR =
  "WebSocket connection to 'ws://127.0.0.1:18970/?token=abc-123' failed: Error in connection establishment: net::ERR_NO_BUFFER_SPACE";

test("the console check ignores only the dev server's hot-reload socket line", () => {
  expect(isHmrSocketLine(HMR)).toBe(true);
  // Any other WebSocket, a different host, a socket without the token, or any other message still counts.
  expect(isHmrSocketLine("WebSocket connection to 'ws://127.0.0.1:18970/live' failed: x")).toBe(false);
  expect(isHmrSocketLine("WebSocket connection to 'ws://example.org:80/?token=abc' failed: x")).toBe(false);
  expect(isHmrSocketLine("Uncaught TypeError: x is not a function")).toBe(false);
  expect(isHmrSocketLine(`Uncaught ${HMR}`)).toBe(false);
});

test("a page error next to an ignored hot-reload line still fails the console check", async ({ page }) => {
  const problems = collectProblems(page);
  await page.setContent("<p>x</p>");
  await page.evaluate((hmr) => {
    console.error(hmr);
    console.error("a real page error");
    console.error("WebSocket connection to 'ws://127.0.0.1:1/other' failed: x");
  }, HMR);
  expect(problems).toEqual([
    "console: a real page error",
    "console: WebSocket connection to 'ws://127.0.0.1:1/other' failed: x",
  ]);
});
