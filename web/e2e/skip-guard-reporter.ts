import type { FullConfig, Reporter, TestCase, TestResult } from "@playwright/test/reporter";

// A test that is skipped in every project runs nowhere: its check is gone and the run still passes. This reporter fails the run when that happens.
// Per-project skips are fine and expected (a test gated to the desktop project skips in the other two). The opt-in perception pass is exempt: it is off
// unless PERCEPTION_DIR is set and asserts nothing. When only some projects were run (--project=...), the guard stays quiet: it cannot tell.
const EXEMPT = /perception\.spec\.ts$/;

class SkipGuard implements Reporter {
  private configured = 0;
  private seen = new Set<string>();
  private outcomes = new Map<string, { ran: boolean; where: string }>();

  onBegin(config: FullConfig) {
    this.configured = config.projects.length;
  }

  onTestEnd(test: TestCase, result: TestResult) {
    const project = test.parent.project()?.name ?? "";
    this.seen.add(project);
    const key = `${test.location.file}::${test.titlePath().slice(3).join(" > ")}`;
    const entry = this.outcomes.get(key) ?? {
      ran: false,
      where: `${test.location.file.replace(/^.*[\\/]e2e[\\/]/, "e2e/")}:${test.location.line} ${test.title}`,
    };
    if (result.status !== "skipped") entry.ran = true;
    this.outcomes.set(key, entry);
  }

  onEnd() {
    if (this.seen.size < this.configured) return;
    const gone = [...this.outcomes.entries()]
      .filter(([key, o]) => !o.ran && !EXEMPT.test(key.split("::")[0] ?? ""))
      .map(([, o]) => o.where);
    if (gone.length === 0) return;
    console.error(`\nSKIP GUARD: ${gone.length} test(s) were skipped in every project, so their check ran nowhere:`);
    for (const g of gone) console.error(`  - ${g}`);
    return Promise.resolve({ status: "failed" as const });
  }
}

export default SkipGuard;
