import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { heldBackInDir, heldBackTexts } from "../../scripts/heldBackInBundle";
import { readCopy } from "../../scripts/publishedCopy";

// The production build checks its own scripts for the text of held-back copy (scripts/check-build.mjs). This proves the check bites: it reads the held-back rows from the copy
// files, as many as the loader holds back; it finds a planted text, in English and in Japanese, however a script writes it; and it does not mistake the name of a row for its text.
const script = (body: string, name = "index.js") => {
  const dir = mkdtempSync(join(tmpdir(), "held-"));
  writeFileSync(join(dir, name), body);
  return dir;
};
const copy = readCopy();
const held = heldBackTexts(copy);
const plant = (key: string, lang: "en" | "ja") => copy.held.find((r) => r.key === key && r.lang === lang)!.text;

describe("the held-back copy check on a built bundle", () => {
  it("reads every held-back row from the copy files, as many as the loader holds back", () => {
    expect(copy.held.length).toBe(copy.loaderHeld);
    expect(copy.held.length).toBeGreaterThan(100);
    // Whole held stems are read too, not only rows held by name.
    expect(copy.held.some((r) => r.key.startsWith("hourly-lead-view."))).toBe(true);
    const keys = held.map((h) => h.key);
    for (const k of ["headroom.Headroom, caveat", "headroom.Download, file note", "headroom.Headroom, load not shown"])
      expect(keys).toContain(k);
  });
  it("finds a held-back text that is put into a script, in each language", () => {
    for (const lang of ["en", "ja"] as const) {
      const text = plant("headroom.Headroom, load not shown", lang);
      expect(heldBackInDir(script(`console.log(${JSON.stringify(text)})`), held)).toEqual([
        "index.js: headroom.Headroom, load not shown",
      ]);
    }
  });
  it("finds a held-back text that a script escapes, or that a data file carries", () => {
    const ja = plant("headroom.Headroom, load not shown", "ja");
    const escaped = JSON.stringify(ja).replace(
      /[^\x20-\x7e]/g,
      (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`,
    );
    expect(heldBackInDir(script(`console.log(${escaped})`), held)).toEqual([
      "index.js: headroom.Headroom, load not shown",
    ]);
    expect(heldBackInDir(script(JSON.stringify({ x: ja }), "copy.json"), held)).toEqual([
      "copy.json: headroom.Headroom, load not shown",
    ]);
  });
  it("finds nothing in a script that only names the row it reads", () => {
    expect(
      heldBackInDir(script('t("Headroom, caveat",{run:i});t("No value, load, level from capacity")'), held),
    ).toEqual([]);
  });
});
