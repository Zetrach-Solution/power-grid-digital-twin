// Layer: web (presentation). Single source: the dataset catalogue the API serves (GET /v1/datasets, generated from dbt's manifest).
// What the Data page does with the catalogue's rows: its groups in the served order, the search, and the words a row's facts are shown in. It holds no dataset, group order or count of
// its own: a dataset added to dbt and published appears here with no change to this file.
import type { Dataset, DatasetFormat, Lang } from "@/data/types";

/** The copy row of a grain, by the grain the contract names. */
export const GRAIN_ROW: Record<Dataset["grain"], string> = {
  station_hour: "Datasets, grain, substation-hour",
  station_year: "Datasets, grain, substation-year",
  station: "Datasets, grain, substation",
};

/** The copy row of a group's name; its one line is the same key with ", line". */
export const GROUP_ROW: Record<Dataset["group"], string> = {
  estimate: "Datasets, group, estimate",
  measured: "Datasets, group, measured",
  register_grid: "Datasets, group, register and grid",
  mesh: "Datasets, group, mesh",
};

/** A dataset's copy key prefix (`stem.row prefix`) as an i18n namespace and the two row keys. */
export function copyKeys(ds: Dataset): { ns: string; title: string; summary: string } {
  const dot = ds.copy.indexOf(".");
  const ns = ds.copy.slice(0, dot);
  const row = ds.copy.slice(dot + 1);
  return { ns, title: `${row}, title`, summary: `${row}, summary` };
}

/** Text folded for matching: NFKC (full-width letters and digits become plain ones) and lower case. */
export const fold = (s: string) => s.normalize("NFKC").toLowerCase();

/**
 * Whether a dataset matches the search: every word of it is found in the title or the one line (in the page's language), the description, a column's name or a column's description.
 * An empty search matches every dataset.
 */
export function matches(ds: Dataset, words: string, title: string, summary: string): boolean {
  const terms = fold(words).split(/\s+/).filter(Boolean);
  if (terms.length === 0) return true;
  const hay = fold([title, summary, ds.description, ...ds.columns.flatMap((c) => [c.name, c.description])].join("\n"));
  return terms.every((t) => hay.includes(t));
}

/** The groups in the order the catalogue serves its rows, each with its rows. */
export function groupsOf(rows: Dataset[]): { group: Dataset["group"]; rows: Dataset[] }[] {
  const out: { group: Dataset["group"]; rows: Dataset[] }[] = [];
  for (const ds of rows) {
    const last = out.find((g) => g.group === ds.group);
    if (last) last.rows.push(ds);
    else out.push({ group: ds.group, rows: [ds] });
  }
  return out;
}

/** The file of one format, or undefined where the dataset has none in it (the row is then not drawn). */
export const fileOf = (ds: Dataset, format: DatasetFormat) => ds.files.find((f) => f.format === format);

/** A size in the page's language: kB under 1 MB, MB above, three significant digits (decimal units, as the file's bytes are counted). */
export function sizeLabel(bytes: number, lang: Lang): string {
  const mb = bytes / 1e6;
  const [value, unit] = mb < 1 ? [bytes / 1e3, "kilobyte"] : [mb, "megabyte"];
  return new Intl.NumberFormat(lang === "ja" ? "ja-JP" : "en-GB", {
    style: "unit",
    unit,
    maximumSignificantDigits: 3,
  }).format(value);
}
