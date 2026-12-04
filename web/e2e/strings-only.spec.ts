import { expect, test, type Page } from "./base";
import { SERVED_COPY } from "../src/data/strings.served";
import { show } from "./helpers";

// No text reaches a page unless it is a copy row. The fixture holds no copy of its own (its copy is exactly the approved rows), and this walks the pages
// in both languages and both audiences: every visible string must be a copy row of the page's language (with its values filled in) or a data value (a
// name, a number, a date).
// It also locks the PM's DROP list: texts the copy rules rule out must not appear on a member page.

const DROPPED = [
  "from public data",
  "Registered capacity",
  "registered capacity",
  "90 percent",
  "brush",
  "Fixture data in this build",
  "Net flow at the cursor, by area",
  "connection offer",
  "the utility's own study governs",
  "Estimates from public data",
  "No indicative value",
  "When there is no value",
  "These are general conditions",
];

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** A copy row taken apart: its literal text around the placeholders, the placeholders' names, and a quick pattern that is tried before the exact walk. */
type Row = { literals: string[]; slots: string[]; quick: RegExp };
type Rows = { exact: Set<string>; rows: Row[]; pieces: Set<string> };

/**
 * Placeholders that only ever hold a count or a share (and every `{kn:...}` figure from the key numbers): they are filled with a number as the page formats it
 * ("1,234", "12.5", "12%"), never with words.
 */
const NUMERIC = new Set(
  (
    "n N m w k count total excluded marked unmarked none n_points n_unplaced hours months threshold limit nPartial nTokyo noTier notValidated " +
    "compared areaTotal within areas matching shown stations rows regions headline share year fy page pages"
  ).split(" "),
);
const NUMBER = /^[-−+]?\d[\d,.]*\s?%?$/;

/** The whitespace rule of the scan: a run of white space reads as one space, and the ends are trimmed. A row's pieces are read by the same rule as the page. */
const squash = (s: string) => s.replace(/\s+/g, " ").trim();

/**
 * The rows of one language only: a Japanese page is checked against the Japanese rows and an English page against the English rows, so text in the other
 * language is reported wherever it shows. A row with no literal text of its own (a placeholder alone, such as "{hour}") is not a pattern: it would
 * accept any text, so what fills it is accepted only as a whole data value (`isData`). The pieces are each row's literal text split at its placeholders,
 * each piece whole: a text node beside a placeholder filled by an element of its own is one of them.
 */
function compile(lang: "en" | "ja"): Rows {
  const exact = new Set<string>();
  const rows: Row[] = [];
  const pieces = new Set<string>();
  for (const stem of Object.values(SERVED_COPY))
    for (const text of Object.values(stem[lang] ?? {})) {
      const slots = [...text.matchAll(/\{([^}]+)\}/g)].map((m) => m[1]!);
      const literals = text.split(/\{[^}]+\}/);
      for (const p of literals) if (squash(p).length > 0) pieces.add(squash(p));
      if (slots.length === 0) exact.add(text);
      else if (literals.some((p) => p.trim().length > 0))
        rows.push({ literals, slots, quick: new RegExp(`^${literals.map(escape).join(".+?")}$`, "s") });
    }
  return { exact, rows, pieces };
}

/**
 * Whether a placeholder may hold this text: a count holds a number; any other placeholder holds a data value (a name, a number, a date or hour) or
 * another row of the same language, whole ("{condition}." holds a condition row).
 */
function fillOk(slot: string, value: string, rows: Rows, depth: number): boolean {
  if (NUMERIC.has(slot) || slot.startsWith("kn:")) return NUMBER.test(value);
  return isData(value) || (depth < 2 && wholeRow(value, rows, depth + 1));
}

/** Whether the text is one row with each placeholder filled by text of that placeholder's shape. Every split of the text is tried, not only the first. */
function wholeRow(text: string, rows: Rows, depth = 0): boolean {
  if (rows.exact.has(text)) return true;
  return rows.rows.some((row) => row.quick.test(text) && fillsRow(text, row, rows, depth));
}
function fillsRow(text: string, row: Row, rows: Rows, depth: number): boolean {
  const { literals, slots } = row;
  if (!text.startsWith(literals[0]!) || !text.endsWith(literals[literals.length - 1]!)) return false;
  const end = text.length - literals[literals.length - 1]!.length;
  const walk = (slot: number, from: number): boolean => {
    const next = literals[slot + 1]!;
    if (slot === slots.length - 1) return end > from && fillOk(slots[slot]!, text.slice(from, end), rows, depth);
    for (let at = text.indexOf(next, from + 1); at !== -1 && at <= end; at = text.indexOf(next, at + 1))
      if (fillOk(slots[slot]!, text.slice(from, at), rows, depth) && walk(slot + 1, at + next.length)) return true;
    return false;
  };
  return walk(0, literals[0]!.length);
}

/**
 * Whether a visible string is a copy row's text, whole (its placeholders filled with text of their shape), or one whole piece of a row's literal text
 * split at its placeholders. A part of a piece is not copy: a short fragment of a row would otherwise stand for the row.
 */
function fromCopy(text: string, rows: Rows): boolean {
  return wholeRow(text, rows) || rows.pieces.has(text);
}

// Dates the page formats in en-GB come with the month's short name ("1 Apr") or its full name ("20 October 2026").
const MONTHS =
  "January|February|March|April|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec";
const DAYS = "Mon|Tue|Wed|Thu|Fri|Sat|Sun";
/** A data value, not copy: a name from the build, a number, a date or hour, a unit, or the mark of an empty value. */
const DATA = new RegExp(
  [
    "^(Substation|Area) [A-C](-\\d+)?$",
    "^エリア[A-C]$", // cjk-ok: ja-ui
    "^Town [A-C]\\d+$",
    "^[A-C]$",
    // an empty value is drawn as a dash, never a zero (the Designer's mark, docs/product/copy/workbench.md)
    "^—$",
    // numbers, units and the dates the page formats itself
    `^[\\d\\s:.,\\-–−+()/%·]*(MW|MVA|FY\\d{4}|${MONTHS}|${DAYS}|[年月日火水木金土週時])*[\\d\\s:.,\\-–−+()/%·年月日火水木金土週時]*$`, // cjk-ok: ja-ui
    `^(${DAYS}|${MONTHS}|[\\d\\s:.,\\-–−+()/%·]|MW|MVA|FY\\d{4}|[年月日火水木金土週時()])+$`, // cjk-ok: ja-ui
    "^fixture-claim-\\w+$",
  ].join("|"),
);

/** A string with the build's names taken out and the separators trimmed: "Remove from the comparison: Substation A-09" is a copy row and a name. */
const withoutNames = (s: string) =>
  s
    .replace(/(Substation|Area) [A-C](-\d+)?|Town [A-C]\d+|エリア[A-C]/g, "") // cjk-ok: ja-ui
    .replace(/^[·:\s]+|[·:\s]+$/g, "")
    .trim();
const isData = (s: string) =>
  // "PGDT" is the product's own name beside its mark in the header bar: a proper name, like a station's, not a sentence.
  DATA.test(s) ||
  withoutNames(s) === "" ||
  s === "PGDT" ||
  s === "estimate-fixture" ||
  s === "stage2_pvaware_fy2024_fixture";

/**
 * A visible string, and for a text node the whole text of each element around it, nearest first. Some rows are drawn across several text nodes of one
 * element: a label broken before its parenthesis (the headroom map's technology tiles), a key drawn as a key cap inside a sentence (the inspector's key
 * lines). Such a node is copy when an element around it holds copy as its whole text; the node alone is a fragment of the row.
 */
type Seen = { text: string; within: string[] };

/** How many elements up from a text node their text is joined, and the longest joined text kept: a row is drawn inside one line, not across a region. */
const JOIN_DEPTH = 3;
const JOIN_LENGTH = 400;

async function visibleStrings(page: Page): Promise<Seen[]> {
  return page.evaluate(
    ({ depth, length }) => {
      // The scan's whitespace rule (`squash`), restated here: this function runs in the page, where the module's own is not in scope.
      const squash = (s: string) => s.replace(/\s+/g, " ").trim();
      const out: { text: string; within: string[] }[] = [];
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const el = n.parentElement;
        if (!el || el.closest("script, style, noscript")) continue;
        if (!el.offsetParent && el.tagName !== "BODY") continue;
        const t = squash(n.textContent ?? "");
        if (!t) continue;
        const within: string[] = [];
        for (
          let up: HTMLElement | null = el, i = 0;
          up && up !== document.body && i < depth;
          up = up.parentElement, i++
        ) {
          const w = squash(up.textContent ?? "");
          if (w.length > length) break;
          if (w !== t && w !== within[within.length - 1]) within.push(w);
        }
        out.push({ text: t, within });
      }
      // Names that are attributes (aria-label, title, placeholder) are visible text to a person too; each is whole, with nothing to join.
      document.querySelectorAll<HTMLElement>("[aria-label], [placeholder], [title]").forEach((el) => {
        for (const a of ["aria-label", "placeholder", "title"]) {
          const v = squash(el.getAttribute(a) ?? "");
          if (v && el.offsetParent) out.push({ text: v, within: [] });
        }
      });
      return out;
    },
    { depth: JOIN_DEPTH, length: JOIN_LENGTH },
  );
}

/** Whether a text, as it stands, is a data value or copy of the page's language. */
const accepted = (s: string, rows: Rows) => isData(s) || fromCopy(s, rows) || fromCopy(withoutNames(s), rows);

/**
 * Why a visible string is not a copy row of the page's language or a data value; null when it is one. A text node that is not copy on its own is
 * accepted only when an element around it holds copy or a data value as its whole text (`Seen`): the row is drawn across that element's text nodes.
 */
function foreignWhy(s: string, rows: Rows, within: readonly string[] = []): string | null {
  if (/\[missing|\[ja\]/.test(s)) return `MARKER: ${s}`;
  if (/\{[A-Za-z_:.]+\}/.test(s)) return `UNFILLED: ${s}`;
  if (accepted(s, rows) || within.some((w) => accepted(w, rows))) return null;
  return s;
}

for (const lang of ["en", "ja"] as const)
  for (const audience of ["member", "internal"] as const) {
    test(`every visible string is a copy row or a data value: ${lang}, ${audience}`, async ({ page }, info) => {
      test.skip(info.project.name !== "desktop", "the strings are the same at every width; one project is enough");
      test.setTimeout(120_000);
      const rows = compile(lang);
      const q = `lang=${lang}${audience === "internal" ? "&audience=internal" : ""}`;
      const foreign = new Set<string>();
      const dropped = new Set<string>();
      const scan = async () => {
        for (const { text: s, within } of await visibleStrings(page)) {
          const why = foreignWhy(s, rows, within);
          if (why) foreign.add(why);
          if (audience === "member")
            for (const d of DROPPED) if (s.includes(d)) dropped.add(`${d} in "${s.slice(0, 80)}"`);
        }
      };
      const pick = async (key: string) => {
        await show(page, "map");
        await page.getByTestId("map-search-input").fill(key);
        await page.getByTestId("map-search-result").first().click();
      };
      await page.goto(`/?${q}`);
      await expect(page.getByTestId("overview")).toBeVisible();
      await scan();
      await page.goto(`/map?${q}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      await scan();
      for (const r of ["function", "time", "display"] as const) {
        await show(page, r);
        await scan();
      }
      // The scale note has a second form when the scale follows the hour.
      await show(page, "function");
      await page.getByTestId("layer-legend-follow").click();
      await scan();
      await page.goto(`/map?layer=headroom&${q}`);
      await expect(page.getByTestId("map-region")).toBeVisible(); // the headroom map opens with nothing selected
      for (const key of ["AREA_A/S02", "AREA_C/S16", "AREA_A/S08", "AREA_B/S06", "AREA_C/S10"]) {
        await pick(key);
        await show(page, "display");
        await scan();
        const claim = page.getByTestId("claim-id");
        if ((await claim.count()) > 0) {
          await claim.click();
          await scan();
        }
      }
      await show(page, "function");
      await scan();
      expect([...foreign], "strings that are neither a copy row nor a data value").toEqual([]);
      expect([...dropped], "texts the copy rules drop, on a member page").toEqual([]);
    });
  }

// The scan itself is checked: strings planted on a page that are not copy rows of that page's language must be reported, and a row of that language
// with its placeholders filled must not be. The foreign strings are a row's label joined to a value (accepted on a Japanese page before issue Zetrach-Solution/power-grid-dt-history#1891), a
// string that only an unrelated row's placeholders could hold ("{n} of {N}" accepted it in English), a row of the other language, and the opening
// clause of a real row of the page's language (a fragment, accepted by substring before backlog row 33). The same row drawn whole across two text
// nodes of one element (its second clause in a <strong>) must not be reported, though each node on its own is a fragment.
const SCOPE_ROW = "Documentation, sources and terms, scope";
const SCOPE = { ja: SERVED_COPY["workbench"]!.ja![SCOPE_ROW]!, en: SERVED_COPY["workbench"]!.en[SCOPE_ROW]! } as const;
/** The row cut after its first clause: the clause alone (without its comma) is the fragment, and the two halves are the row drawn across two nodes. */
const clauses = (row: string, comma: string) => {
  const at = row.indexOf(comma);
  return { fragment: row.slice(0, at), split: [row.slice(0, at + 1), row.slice(at + 1)] as const };
};
const CLAUSES = { ja: clauses(SCOPE.ja, "、"), en: clauses(SCOPE.en, ",") } as const;
const PLANTED = {
  ja: {
    foreign: ["中央値: 18.2", "Overview", "90% of hours: 17.2 MW", CLAUSES.ja.fragment], // cjk-ok: ja-ui
    own: [SERVED_COPY["workbench"]!.ja!["Monitoring, tile, checks, count"]!.replace("{N}", "5").replace("{n}", "3")],
    split: CLAUSES.ja.split,
  },
  en: {
    foreign: ["90% of hours: 17.2 MW", "Median: 18.2", "概要", CLAUSES.en.fragment], // cjk-ok: ja-ui
    own: [SERVED_COPY["workbench"]!.en["Monitoring, tile, checks, count"]!.replace("{N}", "5").replace("{n}", "3")],
    split: CLAUSES.en.split,
  },
} as const;
for (const lang of ["ja", "en"] as const)
  test(`the scan reports a planted string that is not a copy row of the page's language: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "one project is enough");
    const { foreign, own, split } = PLANTED[lang];
    await page.goto(`/map?lang=${lang}`);
    await expect(page.getByTestId("map-region")).toBeVisible();
    await page.evaluate(
      ({ texts, head, tail }) => {
        const line = document.createElement("p");
        const strong = document.createElement("strong");
        strong.textContent = tail;
        line.append(head, strong);
        document.body.appendChild(line);
        for (const t of texts) {
          const el = document.createElement("p");
          el.textContent = t;
          document.body.appendChild(el);
        }
      },
      { texts: [...foreign, ...own], head: split[0], tail: split[1] },
    );
    const rows = compile(lang);
    const seen = await visibleStrings(page);
    // The planted elements are appended at the end of the page, so the last text node with a planted text is the planted one.
    const planted = (t: string) => seen.filter((s) => s.text === t).pop();
    const halves = split.map(squash);
    for (const t of [...foreign, ...own, ...halves]) expect(planted(t), `${t} is visible`).toBeDefined();
    expect(foreign.filter((t) => foreignWhy(t, rows, planted(t)!.within) === null)).toEqual([]);
    expect(own.filter((t) => foreignWhy(t, rows, planted(t)!.within) !== null)).toEqual([]);
    expect(
      halves.filter((t) => foreignWhy(t, rows) === null),
      "each half alone is a fragment",
    ).toEqual([]);
    expect(
      halves.filter((t) => foreignWhy(t, rows, planted(t)!.within) !== null),
      "the halves joined are the row",
    ).toEqual([]);
  });

test("the fixture holds no copy text of its own: its copy is exactly the approved rows", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "one project is enough");
  await page.goto("/map?lang=en");
  const served = await page.evaluate(async () => {
    const path = "/src/data/index.ts";
    const m = await import(/* @vite-ignore */ path);
    return m.gridData.getCopy();
  });
  expect(served).toEqual(SERVED_COPY);
});
