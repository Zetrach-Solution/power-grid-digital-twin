import type { Page } from "@playwright/test";

/**
 * The dev server's hot-reload socket (Vite HMR) can fail to open when the host runs out of socket buffers under a many-worker run. That one console line is ignored, and nothing else:
 * a console error is ignored only when it reports a failed WebSocket to 127.0.0.1 whose address carries a ?token= query. Any other console error, any other WebSocket and every failed
 * request still count as a problem.
 */
export const isHmrSocketLine = (text: string) =>
  /^WebSocket connection to 'wss?:\/\/127\.0\.0\.1:\d+\/\?token=[^']*' failed/.test(text);

/** Starts listening on the page; the returned list is what the page did wrong: console errors and responses of status 400 and over. */
export const collectProblems = (page: Page) => {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !isHmrSocketLine(m.text())) problems.push(`console: ${m.text().slice(0, 200)}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`);
  });
  return problems;
};
