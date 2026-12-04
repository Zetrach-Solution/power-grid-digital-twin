import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// A ranking is a build value served per request. No region fetches one series per area to compare them, and none orders rows by a value it computed.
const files = (dir: string): string[] =>
  readdirSync(dir).flatMap((n) =>
    statSync(join(dir, n)).isDirectory() ? files(join(dir, n)) : n.endsWith(".tsx") ? [join(dir, n)] : [],
  );

describe("no region computes a ranking", () => {
  for (const file of files("src/regions")) {
    it(file, () => {
      const text = readFileSync(file, "utf-8");
      expect(text).not.toMatch(/getAggregate/);
      expect(text).not.toMatch(/\.sort\(\s*\(\s*a\s*,\s*b\s*\)\s*=>\s*a\.value/);
      expect(text).not.toMatch(/a\.value!?\s*-\s*b\.value/);
    });
  }
});
