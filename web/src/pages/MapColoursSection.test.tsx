import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { Copy } from "@/data/types";
import { createI18n } from "@/i18n";
import { MapColoursSection } from "./MapColoursSection";

const drop = (ns: string, key: string): Copy => ({
  ...SERVED_COPY,
  [ns]: {
    en: Object.fromEntries(Object.entries(SERVED_COPY[ns]!.en).filter(([k]) => k !== key)),
    ja: Object.fromEntries(Object.entries(SERVED_COPY[ns]!.ja).filter(([k]) => k !== key)),
  },
});
const render = (c: Copy) =>
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(c, {}, "en")}>
      <MapColoursSection />
    </I18nextProvider>,
  );

describe("the Method page's section on the map's colours", () => {
  it("draws the heading and the colour-steps sentence where both rows are served", () => {
    const html = render(SERVED_COPY);
    expect(html).toContain('id="map-colours"');
    expect(html).toContain("How to read the map&#x27;s colours");
    expect(html).toContain("finer near zero");
  });
  it("is absent, with no missing-copy text, where the heading row is not served", () => {
    const html = render(drop("workbench", "Method, map colours, heading"));
    expect(html).toBe("");
  });
  it("is absent where the sentence's row is not served", () => {
    expect(render(drop("workbench-controls", "Legend, finer near zero"))).toBe("");
  });
});
