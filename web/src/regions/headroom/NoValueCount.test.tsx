import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { MapCounts } from "@/data/types";
import { createI18n } from "@/i18n";
import { NoValueCount } from "./NoValueCount";

const render = (counts: MapCounts | undefined, lang: "en" | "ja") =>
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(SERVED_COPY, {}, lang)}>
      <NoValueCount counts={counts} lang={lang} />
    </I18nextProvider>,
  );

const counts: MapCounts = { units: 5968, withValue: 3122, withoutValue: 2846, byReason: {} };

describe("the no-value count", () => {
  it("reads both figures from the map's own counts, the set the finding strip counts", () => {
    expect(render(counts, "en")).toContain("No reverse-flow headroom value: 2,846 of 5,968 substations");
    expect(render(counts, "ja")).toContain("逆潮流の余地の値なし:5,968か所中2,846か所"); // cjk-ok: ja-ui
  });
  it("is absent, with no placeholder, while the build does not publish the counts", () => {
    expect(render(undefined, "en")).toBe("");
  });
});
