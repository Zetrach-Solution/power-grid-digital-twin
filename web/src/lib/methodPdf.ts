/**
 * The Method page's versioned PDF (docs/design/spec-method-page.md, "The versioned PDF"). The file is the page printed or saved as PDF by the browser, so the page and the file cannot
 * disagree. Its name is the page and the build date, the pattern every member export uses, and neither the name nor the footer carries a release or a run id. There is no product name
 * yet; the name takes it as a prefix the day one is chosen.
 */
export const methodPdfName = (asOf: string): string => `method_${asOf.slice(0, 10)}`;

const BACKSLASH = String.fromCharCode(92);
const QUOTE = String.fromCharCode(34);

const quote = (s: string) =>
  QUOTE +
  s
    .split(BACKSLASH)
    .join(BACKSLASH + BACKSLASH)
    .split(QUOTE)
    .join(BACKSLASH + QUOTE) +
  QUOTE;

/**
 * The footer row as a CSS page-margin box: its text, with the `{page}` and `{pages}` placeholders drawn by the browser's own page counters. Browsers that do not draw page-margin
 * boxes print the page without the footer; the page itself carries the build date in the sections that name it.
 */
export function pageFooterCss(row: string): string {
  const parts = row.split(/(\{page\}|\{pages\})/).filter((p) => p !== "");
  const content = parts
    .map((p) => (p === "{page}" ? "counter(page)" : p === "{pages}" ? "counter(pages)" : quote(p)))
    .join(" ");
  return `@media print { @page { margin: 18mm 16mm 22mm; @bottom-center { content: ${content}; font-size: 9pt; color: #555; } } }`;
}
