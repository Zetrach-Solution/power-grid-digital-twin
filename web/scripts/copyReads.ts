import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

// The copy rows the page's code reads, found by reading the code: the first argument of a translation call (t, or a t renamed tc, tg, th, tw ...), of an existence check
// (i18n.exists, and the local has, ex, wc wrappers around it) and of the two local line and word helpers that read a row where it exists. A literal names a row; a template
// literal names the rows that begin with its fixed part. A key is matched against every stem, not its own namespace, so a key read under the wrong stem is not caught here.
// Keys held in arrays or passed through a variable are not seen. A production build stops on any read the bundle lacks (vite.config.ts).

const CALL =
  /(?:^|[^\w.$])(?:t[a-z]?|has|exists|ex|wc|line|word|\w+\.exists|i18n\.t)\(\s*(?:"((?:[^"\\]|\\.)+)"|`((?:[^`\\]|\\.)+)`)/g;

export interface CopyUse {
  file: string;
  key: string;
  /** True when the key is a template literal's fixed beginning. */
  prefix: boolean;
}

const sources = (dir: string): string[] =>
  readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) return sources(p);
    // Tests, generated copy and the synthetic fixture (which stands in for the data side) are not the page.
    return /\.tsx?$/.test(f) && !/\.test\.|\.d\.ts$|strings\.(served|buildtime)|fixture\.ts|mockApi\.ts/.test(f)
      ? [p]
      : [];
  });

/** Every copy read in the sources under `dir`. */
export function copyReads(dir: string): CopyUse[] {
  const out: CopyUse[] = [];
  for (const f of sources(dir))
    for (const m of readFileSync(f, "utf8").matchAll(CALL)) {
      const file = relative(dir, f).replace(/\\/g, "/");
      if (m[1] !== undefined) out.push({ file, key: m[1], prefix: false });
      else out.push({ file, key: m[2]!.split("${")[0]!, prefix: m[2]!.includes("${") });
    }
  return out;
}

/** The reads that no row of `copy` answers, in either language, as "file: key". A plural's singular row (`_one`) answers its base key. */
export function readsMissing(
  dir: string,
  copy: Record<string, Record<string, Record<string, string>>>,
  reads: CopyUse[] = copyReads(dir),
): string[] {
  const keys = new Set<string>();
  for (const langs of Object.values(copy))
    for (const rows of Object.values(langs)) for (const k of Object.keys(rows)) keys.add(k.replace(/_one$/, ""));
  const all = [...keys];
  return reads
    .filter((r) => (r.prefix ? !all.some((k) => k.startsWith(r.key)) : !keys.has(r.key)))
    .map((r) => `${r.file}: ${r.prefix ? `${r.key}...` : r.key}`);
}
