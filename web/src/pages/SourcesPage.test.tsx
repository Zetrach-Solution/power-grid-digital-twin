import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { Copy } from "@/data/types";
import { createI18n } from "@/i18n";
import { SourcesPage } from "./SourcesPage";

const ROW = "Documentation, sources and terms, notices link";
const withRow: Copy = {
  ...SERVED_COPY,
  workbench: {
    ...SERVED_COPY["workbench"]!,
    en: { ...SERVED_COPY["workbench"]!.en, [ROW]: "Licences of the open-source software in these pages" },
  },
};
// Missing in both languages: a row missing in one takes the other's text.
const without: Copy = {
  ...SERVED_COPY,
  workbench: {
    en: Object.fromEntries(Object.entries(SERVED_COPY["workbench"]!.en).filter(([k]) => k !== ROW)),
    ja: Object.fromEntries(Object.entries(SERVED_COPY["workbench"]!.ja).filter(([k]) => k !== ROW)),
  },
};
const render = (c: Copy) =>
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(c, {}, "en")}>
      <SourcesPage rows={[]} lang="en" />
    </I18nextProvider>,
  );

describe("the Sources and terms tab's notices link", () => {
  it("is a plain link to THIRD_PARTY_NOTICES.txt in the same tab, in the row's words", () => {
    const html = render(withRow);
    expect(html).toContain('href="/THIRD_PARTY_NOTICES.txt"');
    expect(html).toContain("Licences of the open-source software in these pages");
    expect(html).not.toContain("target=");
  });
  it("is not drawn without its row", () => {
    expect(render(without)).not.toContain("THIRD_PARTY_NOTICES");
  });
});
