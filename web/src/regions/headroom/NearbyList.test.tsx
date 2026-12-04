import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { Copy, Unit } from "@/data/types";
import { createI18n } from "@/i18n";
import { NearbyList } from "./NearbyList";

// The three rows are the PM's (Zetrach-Solution/power-grid-dt-history#1435); the test supplies their words itself, so it does not depend on which copy is pinned.
const ROWS = {
  "Card, nearby, heading": "Other substations in {municipality}, on the same value",
  "Card, nearby, note": "Compared on the same screening value; the list is not ordered by value.",
  "Card, nearby, no value": "{n} others in {municipality} show no value on this side.",
  "Card, nearby, no value_one": "{n} other in {municipality} shows no value on this side.",
};
// The optional pair: the same line with its denominator, used where rows are listed above it.
const OF_TOTAL = {
  "Card, nearby, no value, of total": "{n} of the {total} others in {municipality} show no value on this side.",
  "Card, nearby, no value, of total_one": "{n} of the {total} others in {municipality} shows no value on this side.",
};
const without = Object.fromEntries(
  Object.entries(SERVED_COPY["headroom"]!.en).filter(([k]) => !k.startsWith("Card, nearby")),
);
// The Japanese rows are left out with them: a row missing in English takes the Japanese text.
const withRows = (en: Record<string, string>): Copy => ({
  ...SERVED_COPY,
  headroom: {
    en,
    ja: Object.fromEntries(Object.entries(SERVED_COPY["headroom"]!.ja).filter(([k]) => !k.startsWith("Card, nearby"))),
  },
});
const copy = withRows({ ...without, ...ROWS, ...OF_TOTAL });
const copyWithoutTotal = withRows({ ...without, ...ROWS });

const u = (key: string, basis: string | undefined, municipality = "Town 1"): Unit =>
  ({ key, name: key, area: "A", municipality, municipalityCode: "10001", basis }) as unknown as Unit;
const units = [
  u("A/1", "model estimate"),
  u("A/2", "built on a published flow"),
  u("A/3", "model estimate"),
  u("A/4", "model estimate"),
];

const render = (c: Copy, us: Unit[], values: number[]) =>
  renderToStaticMarkup(
    <I18nextProvider i18n={createI18n(c, {}, "en")}>
      <NearbyList units={us} focus="A/1" values={Float32Array.from(values)} lang="en" onSelect={() => undefined} />
    </I18nextProvider>,
  );

describe("the nearby list", () => {
  it("lists the others of the municipality in register order, each with its basis chip, and the count with no value", () => {
    const html = render(copy, units, [5, 90, Number.NaN, 20]);
    expect(html).toContain("Other substations in Town 1, on the same value");
    expect(html).toContain("the list is not ordered by value");
    expect(html).not.toMatch(/rank/i);
    // Register order puts A/2 before A/4.
    expect(html.indexOf("A/2")).toBeLessThan(html.indexOf("A/4"));
    expect(html.match(/data-testid="nearby-chip"/g)).toHaveLength(2);
    expect(html).toContain("Built on a published flow");
    expect(html).toContain("Model estimate");
    expect(html).toContain("1 of the 3 others in Town 1 shows no value on this side.");
  });
  it("draws nothing without its three rows, and nothing where one row would have no chip", () => {
    expect(render(withRows(without), units, [5, 90, 1, 20])).toBe("");
    const odd = [...units, u("A/5", undefined)];
    expect(render(copy, odd, [5, 90, 1, 20, 3])).toBe("");
  });
  it("is the count line alone where no other substation shows a value: no heading, no note, no list", () => {
    const html = render(copy, units, [5, Number.NaN, Number.NaN, Number.NaN]);
    expect(html).toContain("3 others in Town 1 show no value on this side.");
    expect(html).not.toContain("Other substations in Town 1");
    expect(html).not.toContain("the list is not ordered by value");
    expect(html).not.toContain("<ul");
  });
  it("draws nothing where there are no other substations in the municipality", () => {
    expect(render(copy, [units[0]!], [5])).toBe("");
  });
  it("keeps the register order where it differs from the sort by value in both directions", () => {
    // The others read 50, 90 and 20: ascending would be A/4, A/2, A/3 and descending A/3, A/2, A/4; the register's order is A/2, A/3, A/4.
    const html = render(copy, units, [5, 50, 90, 20]);
    const at = (k: string) => html.indexOf(`>${k}<`);
    expect(at("A/2")).toBeGreaterThan(-1);
    expect(at("A/2")).toBeLessThan(at("A/3"));
    expect(at("A/3")).toBeLessThan(at("A/4"));
  });
  it("gives the denominator in the count line where rows are listed above it, in the plural too", () => {
    const html = render(copy, units, [5, 50, Number.NaN, Number.NaN]);
    expect(html).toContain("2 of the 3 others in Town 1 show no value on this side.");
  });
  it("keeps the plain count line where the denominator row is missing, and the section is still drawn", () => {
    const html = render(copyWithoutTotal, units, [5, 50, 90, Number.NaN]);
    expect(html).toContain("1 other in Town 1 shows no value on this side.");
    expect(html).not.toContain("of the");
    expect(html).toContain("Other substations in Town 1");
  });
  it("keeps the plain count line where it stands alone, even with the denominator row served", () => {
    const html = render(copy, units, [5, Number.NaN, Number.NaN, Number.NaN]);
    expect(html).toContain("3 others in Town 1 show no value on this side.");
    expect(html).not.toContain("of the");
  });
});
