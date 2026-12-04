import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// No page reads what the disclosure rules hold back (dt/core/disclosure_rules.py), for any audience: a held-back stem whole, and a held-back row by name. The build's
// published copy leaves them out (issue Zetrach-Solution/power-grid-dt-history#1535), so a page that read one would show "[missing copy: ...]". The lists are read from that file, so this follows it.
const rules = readFileSync(join(__dirname, "../../../dt/core/disclosure_rules.py"), "utf8");
const listOf = (name: string): string[] => {
  const start = rules.indexOf(`${name} = (`);
  const rest = rules.slice(start).split(String.fromCharCode(10));
  const end = rest.findIndex((l, i) => i > 0 && /^\S/.test(l));
  return rest
    .slice(0, end === -1 ? undefined : end)
    .flatMap((l) => [...l.split("#")[0]!.matchAll(/"([^"]+)"/g)].map((x) => x[1]!));
};
const HELD_STEMS = listOf("COPY_HELD_BACK_STEMS");
const HELD_KEYS = listOf("COPY_HELD_BACK_KEYS");

// The fixture stands in for the data side, which builds both audiences' files, so it is not a page and is not scanned.
const sources = (dir: string): string[] =>
  readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.tsx?$/.test(f) && !/\.test\.|strings\.(served|buildtime)|schema\.d|fixture\.ts/.test(f) ? [p] : [];
  });
const files = sources(join(__dirname, ".."));

describe("what a member's page may read from the copy", () => {
  it("the lists were read", () => {
    expect(HELD_STEMS).toContain("hourly-lead-view");
    expect(HELD_KEYS.length).toBeGreaterThan(3);
  });
  it("no source reads a held-back stem", () => {
    for (const stem of HELD_STEMS)
      for (const f of files)
        expect(readFileSync(f, "utf8"), `${f} reads the held stem ${stem}`).not.toContain(`"${stem}"`);
  });
  it("no source reads a held-back row by name", () => {
    for (const key of HELD_KEYS) {
      const row = key.slice(key.indexOf(".") + 1);
      for (const f of files)
        expect(readFileSync(f, "utf8"), `${f} reads the held-back row ${key}`).not.toContain(`"${row}"`);
    }
  });
});
