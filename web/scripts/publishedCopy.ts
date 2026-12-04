import { spawnSync } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// The product copy of this tree, read by the loader's own rule (web/scripts/bundle_rows.py calls db/pub/load_product_text.py rows_of()). The build carries the published rows;
// the held-back rows are read only so the bundle can be checked for them. Nothing here decides which rows are published.

const ROOT = fileURLToPath(new URL("../..", import.meta.url));
export const COPY_DIR = join(ROOT, "docs", "product", "copy");

export interface CopyRow {
  key: string;
  lang: "en" | "ja";
  text: string;
}
export interface CopyRead {
  /** The rows rows_of() loads: every published row, after the loader's stops. */
  published: CopyRow[];
  /** Every row copy_class() holds back, whole held stems included. Never put into a bundle. */
  held: CopyRow[];
  /** The held-back count rows_of() reports; the reader has already stopped if `held` differs from it. */
  loaderHeld: number;
}
type Nested = Record<string, Record<"en" | "ja", Record<string, string>>>;

/** The project's Python environment: PGDT_PYTHON where it is set, else the repository's .venv. No other interpreter is tried, so a missing environment stops the build by name. */
export function projectPython(): string {
  if (process.env.PGDT_PYTHON) return process.env.PGDT_PYTHON;
  for (const p of [join(ROOT, ".venv", "Scripts", "python.exe"), join(ROOT, ".venv", "bin", "python")])
    if (existsSync(p)) return p;
  throw new Error(
    `no Python environment at ${join(ROOT, ".venv")} (set PGDT_PYTHON or create it as CLAUDE.md says): the product copy is read by the loader's rule, in Python`,
  );
}

/** Reads the copy (this tree's; another folder is for the tests). It throws, with the loader's message, wherever the loader stops. */
export function readCopy(copyDir = COPY_DIR): CopyRead {
  const r = spawnSync(projectPython(), ["-I", join(ROOT, "web", "scripts", "bundle_rows.py"), "--copy-dir", copyDir], {
    encoding: "utf8",
    maxBuffer: 1 << 26,
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
  });
  if (r.status !== 0)
    throw new Error(
      `the product copy did not pass the loader's rule (web/scripts/bundle_rows.py): ${(r.stderr || r.stdout || String(r.error)).trim()}`,
    );
  return JSON.parse(r.stdout) as CopyRead;
}

/** Each copy file's rows, {name: {en: {row: text}, ja: {row: text}}}, for {name: file text} read anywhere (a pinned commit, a test), by the one reader's rule
 * (dt/publish/product_text.py parse(), through web/scripts/bundle_rows.py --texts). It throws, with the reader's message for every file the reader stops on. */
export function parseCopyTexts(texts: Record<string, string>): Nested {
  const r = spawnSync(projectPython(), ["-I", join(ROOT, "web", "scripts", "bundle_rows.py"), "--texts"], {
    input: JSON.stringify(texts),
    encoding: "utf8",
    maxBuffer: 1 << 26,
    env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
  });
  if (r.status !== 0)
    throw new Error(
      `the product copy did not pass the reader's rule (dt/publish/product_text.py): ${(r.stderr || r.stdout || String(r.error)).trim()}`,
    );
  return JSON.parse(r.stdout) as Nested;
}

/** The rows in the page's shape, {stem: {en: {row: text}, ja: {row: text}}}, from keys `stem.row`. */
export function nest(rows: CopyRow[]): Nested {
  const out: Nested = {};
  for (const { key, lang, text } of rows) {
    const dot = key.indexOf(".");
    const stem = key.slice(0, dot);
    (out[stem] ??= { en: {}, ja: {} })[lang][key.slice(dot + 1)] = text;
  }
  return out;
}

/** The copy files, so a development server reloads the copy when one changes. */
export const copyFiles = (): string[] =>
  readdirSync(COPY_DIR)
    .filter((f) => f.endsWith(".md"))
    .map((f) => join(COPY_DIR, f));
