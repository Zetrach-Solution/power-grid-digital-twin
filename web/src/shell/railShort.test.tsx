import { ListChecks } from "lucide-react";
import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { Copy, Lang } from "@/data/types";
import { createI18n } from "@/i18n";
import { Rail, type RailItem } from "./Rail";

// The data module reads the address at load; the test runs without a window.
vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = { location: { search: "", origin: "http://localhost" } };
});
vi.mock("@/state/store", () => ({ useGrid: () => ({}) }));

const { useRailItems } = await import("./ControlChrome");

// The rail's short Monitoring label (the Designer, Zetrach-Solution/power-grid-dt-history#1542 and Zetrach-Solution/power-grid-dt-history#1509; the PM's row "Rail, monitoring, short", Zetrach-Solution/power-grid-dt-history#1556): the rail writes the short row under the icon, read from the served
// copy by its key, and the link is named by it where it is drawn; the full row stays the title, the name where the rail draws no text, and the More sheet's row.
const row = (lang: Lang, key: string) => SERVED_COPY["workbench"]![lang]![key]!;

const itemsFor = (copy: Copy, lang: Lang) => {
  let items: RailItem[] = [];
  const Probe = () => {
    items = useRailItems();
    return null;
  };
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(copy, {}, lang)}>
      <MemoryRouter initialEntries={["/"]}>
        <Probe />
      </MemoryRouter>
    </I18nextProvider>,
  );
  return items;
};

describe("the rail's short Monitoring label", () => {
  for (const lang of ["en", "ja"] as const)
    it(`takes the short row and the full row from the served copy by their keys: ${lang}`, () => {
      const monitoring = itemsFor(SERVED_COPY, lang).find((i) => i.path === "/monitoring")!;
      expect(monitoring.label).toBe(row(lang, "Rail, monitoring"));
      expect(monitoring.shortLabel).toBe(row(lang, "Rail, monitoring, short"));
      expect(monitoring.shortLabel).not.toBe(monitoring.label);
    });

  it("is absent where the short row is not served", () => {
    const drop = (o: Record<string, string>) =>
      Object.fromEntries(Object.entries(o).filter(([k]) => k !== "Rail, monitoring, short"));
    const copy = {
      ...SERVED_COPY,
      workbench: { en: drop(SERVED_COPY["workbench"]!.en!), ja: drop(SERVED_COPY["workbench"]!.ja!) },
    } as Copy;
    expect(itemsFor(copy, "en").find((i) => i.path === "/monitoring")!.shortLabel).toBeUndefined();
  });

  it("is drawn where the rail draws text and names the link there; the full label is the title and, where no text is drawn, the name", () => {
    const item: RailItem = {
      path: "/monitoring",
      label: "Full name",
      shortLabel: "Short",
      icon: ListChecks,
      group: "lookup",
    };
    const h = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/"]}>
        <Rail items={[item]} label="Navigation" search="?lang=en" />
      </MemoryRouter>,
    );
    const link = h.match(/<a[^>]*data-testid="rail-\/monitoring"[^>]*>/)![0];
    // No aria-label: the name is the link's text, so it follows whichever label the width draws (WCAG 2.5.3; the Designer, Zetrach-Solution/power-grid-dt-history#1509).
    expect(link).not.toContain("aria-label");
    expect(link).toContain('title="Full name"');
    // The short label is drawn below 640 px and from 1100 px up, and hidden (out of the name) from 640 to 1099 px.
    const drawn = h.match(/<span class="([^"]*)" data-testid="rail-label">Short<\/span>/)!;
    expect(drawn[1]).toContain("sm:max-desk:hidden");
    expect(drawn[1]).not.toContain("sr-only");
    // The full label names the link only from 640 to 1099 px, where the rail draws no text.
    const undrawn = h.match(/<span class="([^"]*)" data-testid="rail-label-undrawn">Full name<\/span>/)!;
    expect(undrawn[1]!.split(" ")).toEqual(["hidden", "sm:max-desk:block", "sm:max-desk:sr-only"]);
  });

  it("leaves an item without a short row as it was: its label is the text and the name, with no aria-label", () => {
    const item: RailItem = { path: "/data", label: "Data", icon: ListChecks, group: "lookup" };
    const h = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/"]}>
        <Rail items={[item]} label="Navigation" search="?lang=en" />
      </MemoryRouter>,
    );
    const link = h.match(/<a[^>]*data-testid="rail-\/data"[^>]*>/)![0];
    expect(link).not.toContain("aria-label");
    expect(h).toMatch(/data-testid="rail-label">Data</);
    expect(h).not.toContain("rail-label-undrawn");
  });
});
