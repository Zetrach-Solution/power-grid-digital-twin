import { createHash } from "node:crypto";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Which spec files one CI shard runs: PGDT_E2E_SHARD=I/N (.github/workflows/e2e.yml, the `e2e` jobs). A spec file belongs to the shard its path from the repository root hashes
// to, by the rule the unit tests' shards use (tests/ci_shard.py: sha256, its first 16 hex digits, modulo N, plus one), so the N shards run every spec exactly once.
// A file, not a test, is the unit: the three projects of a test run in the same shard, which the skip guard (skip-guard-reporter.ts) needs to see a test skipped
// in every project. Playwright's own --shard would split a file's projects across shards. Without the variable every spec runs, as before.
const DIR = fileURLToPath(new URL(".", import.meta.url));

export function shardOf(path: string, of: number): number {
  const head = createHash("sha256").update(path, "utf8").digest("hex").slice(0, 16);
  return Number(BigInt(`0x${head}`) % BigInt(of)) + 1;
}

export function specsOf(shard: number, of: number, files: string[]): string[] {
  return files.filter((f) => shardOf(`web/e2e/${f}`, of) === shard);
}

export function specFiles(): string[] {
  const files = readdirSync(DIR).filter((f) => f.endsWith(".spec.ts"));
  return files.sort();
}

export function shardSpecs(spec: string | undefined): { testMatch?: string[] } {
  if (!spec) return {};
  const m = /^([1-9]\d*)\/([1-9]\d*)$/.exec(spec.trim());
  const [shard, of] = [Number(m?.[1]), Number(m?.[2])];
  if (!m || shard > of) throw new Error(`PGDT_E2E_SHARD takes I/N with 1 <= I <= N, not "${spec}"`);
  return { testMatch: specsOf(shard, of, specFiles()).map((f) => `**/e2e/${f}`) };
}
