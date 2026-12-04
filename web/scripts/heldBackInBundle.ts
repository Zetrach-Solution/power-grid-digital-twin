import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { readCopy, type CopyRead } from "./publishedCopy";

// The last guard on the production bundle: it carries no text of a row the disclosure rules hold back (dt/core/disclosure_rules.py). The held-back rows are read from the copy
// files themselves (docs/product/copy, whole held stems included) by the loader's rule, never from the bundle's own published copy, which by construction has none of them and so
// could only ever pass.

/** A shorter text (a dash, "Play") cannot be told from other text in a script, and says nothing. */
const MIN_LENGTH = 12;

export interface HeldText {
  key: string;
  text: string;
}

/**
 * The text of every held-back row, in each language, as the copy files carry it. A text that a published row also carries ("Play", a dash), whole or inside its own text
 * ("Find a substation" inside "Find a substation by name, code or municipality"), is not held back in any sense that can be found in a bundle that carries the published rows,
 * so it is left out.
 */
export function heldBackTexts(copy: CopyRead = readCopy()): HeldText[] {
  if (copy.held.length === 0 || copy.held.length !== copy.loaderHeld)
    throw new Error(
      `the held-back rows were not read from the copy files (${copy.held.length} read, ${copy.loaderHeld} by the loader)`,
    );
  const published = copy.published.map((r) => r.text);
  return copy.held
    .map(({ key, text }) => ({ key, text }))
    .filter((h) => h.text.length >= MIN_LENGTH && !published.some((p) => p.includes(h.text)));
}

/** A text as a script may hold it: as written, as a JSON string body (quotes and backslashes escaped), and with every non-ASCII character escaped as \uXXXX. */
const forms = (text: string): string[] => {
  const json = JSON.stringify(text).slice(1, -1);
  const ascii = json.replace(/[^\x20-\x7e]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
  return [
    ...new Set([text, json, ascii, ascii.replace(/\\u[0-9a-f]{4}/g, (u) => u.toUpperCase().replace("\\U", "\\u"))]),
  ];
};

/** The held-back rows whose text is in a script or a data file of `dir`. The key names a page reads are not the text, so only the text counts. */
export function heldBackInDir(dir: string, texts: HeldText[] = heldBackTexts()): string[] {
  const found = new Set<string>();
  for (const f of readdirSync(dir).filter((x) => x.endsWith(".js") || x.endsWith(".json"))) {
    const js = readFileSync(join(dir, f), "utf8");
    for (const { key, text } of texts) if (forms(text).some((s) => js.includes(s))) found.add(`${f}: ${key}`);
  }
  return [...found];
}

if (process.argv[2]) {
  const texts = heldBackTexts();
  const found = heldBackInDir(process.argv[2], texts);
  for (const f of found) console.error(`FAIL the production bundle carries held-back copy (${f})`);
  if (found.length === 0) console.log(`OK ${texts.length} held-back texts checked, none in ${process.argv[2]}`);
  process.exit(found.length ? 1 : 0);
}
