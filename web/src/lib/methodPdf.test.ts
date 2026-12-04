import { describe, expect, it } from "vitest";
import { methodPdfName, pageFooterCss } from "./methodPdf";

describe("the method PDF", () => {
  it("is named for the page and the build date, with no release or run id", () => {
    expect(methodPdfName("2026-11-08")).toBe("method_2026-11-08");
    expect(methodPdfName("2026-11-08T03:00:00Z")).toBe("method_2026-11-08");
  });
  it("draws the footer row with the browser's page counters in place of the placeholders", () => {
    const css = pageFooterCss("Indicative headroom · estimate built 8 Nov 2026 · page {page} of {pages}");
    expect(css).toContain('"Indicative headroom · estimate built 8 Nov 2026 · page "');
    expect(css).toContain("counter(page)");
    expect(css).toContain("counter(pages)");
    expect(css).not.toContain("{page}");
  });
  it("escapes a quote and a backslash in the row", () => {
    const bs = String.fromCharCode(92);
    const q = String.fromCharCode(34);
    const row = `a ${q}b${q} ${bs} c`;
    expect(pageFooterCss(row)).toContain(`${q}a ${bs}${q}b${bs}${q} ${bs}${bs} c${q}`);
  });
});
