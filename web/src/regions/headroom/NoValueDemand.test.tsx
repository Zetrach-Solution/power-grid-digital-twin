import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { MapCounts } from "@/data/types";
import { createI18n } from "@/i18n";
import { NoValueDemand } from "./NoValueDemand";

const render = (counts: MapCounts | undefined, lang: "en" | "ja") =>
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(SERVED_COPY, {}, lang)}>
      <NoValueDemand counts={counts} lang={lang} />
    </I18nextProvider>,
  );

const counts: MapCounts = {
  units: 120,
  withValue: 30,
  withoutValue: 90,
  byReason: { "no-published-flow": 50, "negative-demand": 25, "series-shared": 9, "no-covariates": 6 },
};

describe("the demand-side no-value count", () => {
  it("binds both figures to the map's own counts and lists each reason with its count", () => {
    const html = render(counts, "en");
    expect(html).toContain("No load headroom value: 90 of 120 substations");
    expect(html).toContain(": 50<");
    expect(html).toContain(": 25<");
  });
  it("adds series-shared and no-covariates into one line", () => {
    const html = render(counts, "en");
    expect(html.match(/No series of its own: 15</g)).toHaveLength(1);
    expect(html).not.toContain("No series of its own: 9");
    expect(html).not.toContain("No series of its own: 6");
  });
  it("says it in Japanese from the same counts", () => {
    expect(render(counts, "ja")).toContain("需要の余地の値なし:120か所中90か所"); // cjk-ok: ja-ui
  });
  it("shows no line for a reason the page does not know, and nothing without counts", () => {
    const html = render({ ...counts, byReason: { "something-new": 90 } }, "en");
    expect(html).toContain("90 of 120");
    expect(html).not.toContain("<li");
    expect(render(undefined, "en")).toBe("");
  });
  it("shows nothing while the count row is not in the served copy: no key, no placeholder", () => {
    const { headroom, "workbench-controls": controls, ...rest } = SERVED_COPY;
    const without = { ...rest, headroom: { en: {}, ja: {} }, "workbench-controls": { en: {}, ja: {} } };
    const html = renderToStaticMarkup(
      <I18nextProvider i18n={createI18n(without as typeof SERVED_COPY, {}, "en")}>
        <NoValueDemand counts={counts} lang="en" />
      </I18nextProvider>,
    );
    void headroom;
    void controls;
    expect(html).toBe("");
  });
});
