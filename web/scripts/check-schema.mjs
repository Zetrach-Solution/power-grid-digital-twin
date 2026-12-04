// Fails when the committed generated types differ from a fresh generation from the API description, so the types can never drift from the contract.
// The description is the one `gen:api` reads; when the API publishes dt/api/openapi.json, change SPEC here and in package.json together.
import { execFileSync } from "node:child_process";
import { readFileSync, rmSync } from "node:fs";

const SPEC = "../dt/api/openapi.yaml";
const COMMITTED = "src/data/schema.d.ts";
// The generated file is committed as generated (it is in .prettierignore), so the fresh one is compared as generated; removed afterwards.
const FRESH = "src/data/.schema-check.d.ts";

try {
  execFileSync("npx", ["openapi-typescript", SPEC, "-o", FRESH], { stdio: "pipe", shell: true });
  const norm = (f) => readFileSync(f, "utf8").replace(/\r\n/g, "\n");
  if (norm(FRESH) !== norm(COMMITTED)) {
    console.error(`FAIL ${COMMITTED} differs from a fresh generation from ${SPEC}. Run: npm run gen:api`);
    process.exitCode = 1;
  } else console.log(`OK ${COMMITTED} matches a fresh generation from ${SPEC}`);
} finally {
  rmSync(FRESH, { force: true });
}
