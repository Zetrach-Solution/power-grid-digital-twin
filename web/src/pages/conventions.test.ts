import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// The shape of a read-only route's web view (backlog row 56, slice 3; docs/architecture/backend.md, "Adding a read-only route and its view"):
//   1. every route the API client reads (src/data/api.ts) is a path of the contract, as the generated types hold it (src/data/schema.d.ts), and the contract mock
//      (src/data/mockApi.ts) answers it, so src/data/api.test.ts can hold the client to the fixture;
//   2. every page (src/pages/<Name>.tsx) has a unit test beside it (<Name>*.test.tsx).
// The copy rows a page reads are held by the build (scripts/copyReads.ts), so they are not repeated here.
const SRC = join(__dirname, "..");
const read = (p: string) => readFileSync(join(SRC, p), "utf8");
const all = (text: string, re: RegExp) => [...text.matchAll(re)].map((m) => m[1]!);
// The mock writes a path parameter as :name and the contract as {name}: both become one placeholder.
const anyParam = (p: string) => p.replace(/\{[^}]+\}|:[A-Za-z]+/g, "*");

const contract = new Set(all(read("data/schema.d.ts"), /^ {4}"(\/[^"]*)": \{/gm));
const mocked = new Set(all(read("data/mockApi.ts"), /url\(["`]([^"`]+)["`]\)/g).map(anyParam));
const clientReads = [...new Set(all(read("data/api.ts"), /client\.GET\("([^"]+)"/g))];

function readGaps(path: string): string[] {
  return [
    ...(contract.has(path) ? [] : ["not a path of the contract"]),
    ...(mocked.has(anyParam(path)) ? [] : ["no handler in the contract mock"]),
  ];
}

/** Each name with what it misses, for the names that miss something. */
const gapsOf = (names: readonly string[], gaps: (name: string) => string[]) =>
  Object.fromEntries(names.map((n): [string, string[]] => [n, gaps(n)]).filter(([, g]) => g.length > 0));

function pageGaps(page: string, files: readonly string[]): string[] {
  const stem = page.replace(/\.tsx$/, "");
  return files.some((f) => f.startsWith(stem) && /\.test\.tsx?$/.test(f)) ? [] : ["no unit test beside it"];
}

// The pages written before the convention, with what each misses. The list may only shrink: a new page comes with its test.
const KNOWN_GAPS: Record<string, string[]> = Object.fromEntries(
  [
    "AboutPage.tsx",
    "DataTabs.tsx",
    "DatasetsPage.tsx",
    "DocsModule.tsx",
    "MapPage.tsx",
    "MonitoringModule.tsx",
    "Overview.tsx",
    "ValidationPage.tsx",
  ].map((p) => [p, ["no unit test beside it"]]),
);

describe("the shape of a route's web view", () => {
  it("every route the client reads is a contract path the mock answers", () => {
    expect(clientReads.length).toBeGreaterThanOrEqual(15);
    expect(gapsOf(clientReads, readGaps)).toEqual({});
  });

  it("every page has a unit test beside it, or is a known gap", () => {
    const files = readdirSync(join(SRC, "pages"));
    const pages = files.filter((f) => /^[A-Z]\w*\.tsx$/.test(f));
    expect(pages.length).toBeGreaterThanOrEqual(10);
    expect(gapsOf(pages, (p) => pageGaps(p, files))).toEqual(KNOWN_GAPS);
  });

  it("finds a read the mock does not answer, a path outside the contract and a page with no test", () => {
    expect(readGaps("/v1/version")).toEqual([]);
    expect(readGaps("/v1/stations/{key}/series")).toEqual([]);
    expect(readGaps("/v1/example")).toEqual(["not a path of the contract", "no handler in the contract mock"]);
    expect(pageGaps("ExamplePage.tsx", ["ExamplePage.tsx", "Example.test.tsx"])).toEqual(["no unit test beside it"]);
    expect(pageGaps("ExamplePage.tsx", ["ExamplePage.tsx", "ExamplePage.test.tsx"])).toEqual([]);
  });
});
