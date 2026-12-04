// The licence texts of what a production build ships. BSD-3-Clause (MapLibre GL, @protomaps/basemaps and others) asks that the licence text travel with the redistributed code, and the
// SIL OFL fonts and MIT packages ask the same, so the build writes THIRD_PARTY_NOTICES.txt beside the page: for every package whose code or file is in the bundle, its name, version,
// licence and the licence file the package carries.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";

// Packages that ship no licence file: their text is kept in web/licenses/, copied from the package's repository.
const SUPPLIED: Record<string, string> = { "@protomaps/basemaps": "protomaps-basemaps.txt", pmtiles: "pmtiles.txt" };
const here = path.dirname(fileURLToPath(import.meta.url));

const PACKAGE = /node_modules[\\/]((?:@[^\\/]+[\\/])?[^\\/]+)[\\/]/;

function packageRoot(id: string): string | null {
  const m = PACKAGE.exec(id.replace(/\?.*$/, ""));
  if (!m) return null;
  const at = id.lastIndexOf(m[0]);
  return id.slice(0, at + m[0].length - 1);
}

function describe(root: string) {
  const pkg = JSON.parse(readFileSync(path.join(root, "package.json"), "utf8")) as {
    name: string;
    version: string;
    license?: string | { type?: string };
  };
  const file = readdirSync(root).find((f) => /^(licen[cs]e|copying)(\.|$)/i.test(f));
  // Apache-2.0 asks that a NOTICE file the package carries travel with its licence text.
  const notice = readdirSync(root).find((f) => /^notice(\.|$)/i.test(f));
  return {
    name: pkg.name,
    version: pkg.version,
    license: typeof pkg.license === "string" ? pkg.license : (pkg.license?.type ?? "see the package"),
    text: file
      ? [
          readFileSync(path.join(root, file), "utf8").trim(),
          notice ? readFileSync(path.join(root, notice), "utf8").trim() : "",
        ]
          .filter(Boolean)
          .join("\n\n")
      : SUPPLIED[pkg.name] !== undefined
        ? readFileSync(path.join(here, "..", "licenses", SUPPLIED[pkg.name]!), "utf8").trim()
        : null,
  };
}

/** A Vite plugin: at the end of a production build, writes THIRD_PARTY_NOTICES.txt from the modules and files that went into the bundle. */
export function thirdPartyNotices(): Plugin {
  return {
    name: "third-party-notices",
    apply: "build",
    generateBundle(_, bundle) {
      const roots = new Set<string>();
      for (const item of Object.values(bundle)) {
        const ids = item.type === "chunk" ? Object.keys(item.modules) : (item.originalFileNames ?? []);
        for (const id of ids) {
          const abs = path.isAbsolute(id) ? id : path.resolve(process.cwd(), id);
          const root = packageRoot(abs);
          if (root && existsSync(path.join(root, "package.json"))) roots.add(root);
        }
      }
      // A package that reaches the bundle from two places (two copies of one version) is one entry.
      const unique = new Map([...roots].map(describe).map((p) => [`${p.name}@${p.version}`, p] as const));
      const packages = [...unique.values()].sort(
        (a, b) => a.name.localeCompare(b.name) || a.version.localeCompare(b.version),
      );
      // The place-name glyph files (public/glyphs, a build input outside git, checked against glyphs.manifest.json) are Noto Sans JP, published by GSI under the SIL OFL 1.1: their
      // licence text is the font package's own, so it travels with them whenever they are in the build.
      const glyphs = path.join(here, "..", "public", "glyphs", "NotoSansJP-Regular");
      const font = packages.find((p) => p.name === "@fontsource/noto-sans-jp");
      const entries = existsSync(glyphs)
        ? [
            ...packages,
            {
              name: "Noto Sans JP glyph files (gsi-cyberjapan/optimal_bvmap)",
              version: "pinned commit in scripts/glyphs.manifest.json",
              license: "SIL OFL 1.1",
              text: font?.text ?? null,
            },
          ]
        : packages;
      const body = entries
        .map(
          (p) =>
            `${p.name} ${p.version}\nLicence: ${p.license}\n\n${p.text ?? "(the package carries no licence file; see its repository)"}`,
        )
        .join(`\n\n${"-".repeat(72)}\n\n`);
      this.emitFile({
        type: "asset",
        fileName: "THIRD_PARTY_NOTICES.txt",
        source: `Third-party software and fonts in this build, with their licences.\n\n${"=".repeat(72)}\n\n${body}\n`,
      });
    },
  };
}
