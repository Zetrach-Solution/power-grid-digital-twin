import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import type { Copy } from "@/data/types";
import { createI18n } from "@/i18n";
import { layerOf } from "./layerOf";
import { SizeMarkControl } from "./SizeMarkControl";

const grid = vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = { location: { search: "", origin: "http://localhost" } };
  return { areas: [] as string[], direction: "reverse" };
});
// The typed size, as a server render sees it: null until the member types one.
const mark = vi.hoisted(() => ({ size: null as number | null }));
vi.mock("@/state/sizeMark", () => ({
  useSizeMark: (select?: (s: { size: number | null; set: () => void }) => unknown) => {
    const state = { size: mark.size, set: () => undefined };
    return select ? select(state) : state;
  },
}));
vi.mock("@/state/store", () => ({
  useGrid: (select?: (s: typeof grid) => unknown) => (select ? select(grid) : grid),
}));

// The toolbar's size mark: each drawn only where its rows are served; the other layers are plain links to their pages; no size is marked until one is typed.
const MARK = {
  "Size mark, heading": "Mark a size",
  "Size mark, heading, set": "Mark a size · {size} MW",
  "Size mark, size": "Size (MW)",
  "Size mark, size, hint": "Type a size in MW, above 0.",
  "Size mark, clear": "Clear the mark",
  "Size mark, side, generation side": "Reverse-flow side",
  "Size mark, statement": "Marked: at least {size} MW in {share}% of hours.",
  "Size mark, count, generation side": "{marked} of the {total} are marked.",
  "Size mark, caveat": "A statement about this estimate.",
  "Size mark, no value": "Substations with no value are neither marked nor counted.",
};
const copy = (extra: Record<string, Record<string, string>>, drop: string[] = []): Copy => {
  const out: Record<string, { en: Record<string, string>; ja: Record<string, string> }> = JSON.parse(
    JSON.stringify(SERVED_COPY),
  );
  for (const [ns, rows] of Object.entries(extra)) out[ns] = { en: { ...out[ns]?.en, ...rows }, ja: out[ns]?.ja ?? {} };
  for (const k of drop) for (const ns of Object.keys(out)) for (const l of ["en", "ja"] as const) delete out[ns]![l][k];
  return out as unknown as Copy;
};
const render = (c: Copy, node: React.ReactElement, share = 90) => {
  const qc = new QueryClient();
  qc.setQueryData(["bundle"], { audience: "member", headroomKinds: ["reverse"], units: [] });
  qc.setQueryData(["key-numbers"], { headroom: { share_of_hours: share } });
  qc.setQueryData(["headroom-map", "reverse"], { kind: "reverse", values: Float32Array.from([]), scale: 12 });
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <I18nextProvider i18n={createI18n(c, {}, "en")}>
        <MemoryRouter initialEntries={["/map?layer=headroom&lang=en"]}>{node}</MemoryRouter>
      </I18nextProvider>
    </QueryClientProvider>,
  );
};

describe("the layer in view", () => {
  it("reads the layer in view from the address and the series: headroom by the address, PV or total demand when it is the one series, net flow otherwise", () => {
    const at = (q: string, series: string[]) => layerOf(new URLSearchParams(q), series);
    expect(at("layer=headroom", ["pv"])).toBe("headroom");
    expect(at("", ["net"])).toBe("net");
    expect(at("layer=pv", ["pv"])).toBe("pv");
    expect(at("layer=demand", ["demand"])).toBe("demand");
    expect(at("layer=net", ["net", "pv"])).toBe("net");
  });
});

describe("the size mark", () => {
  it("is drawn closed, with no size marked and no statement until one is typed", () => {
    const html = render(copy({ headroom: MARK }), <SizeMarkControl />);
    expect(html).toContain("Mark a size");
    expect(html).not.toContain("size-mark-strip");
    expect(html).not.toContain("size-mark-panel");
  });
  it("is not drawn without any one of its rows", () => {
    for (const row of Object.keys(MARK))
      expect(render(copy({ headroom: MARK }, [row]), <SizeMarkControl />), row).toBe("");
  });
  it("has no default: no size is set until one is typed, so no strip, no marked heading and no figure", () => {
    mark.size = null;
    const html = render(copy({ headroom: MARK }), <SizeMarkControl />);
    expect(html).toContain("Mark a size");
    expect(html).not.toContain("Mark a size ·");
    expect(html).not.toContain("size-mark-strip");
    expect(html).not.toMatch(/\d\s*MW/);
  });
  it("states the share of hours from the key numbers, whatever they are, and types none", () => {
    mark.size = 6;
    expect(render(copy({ headroom: MARK }), <SizeMarkControl />, 90)).toContain("in 90% of hours");
    expect(render(copy({ headroom: MARK }), <SizeMarkControl />, 85)).toContain("in 85% of hours");
    expect(MARK["Size mark, statement"]).not.toMatch(/\d+%/);
    mark.size = null;
  });
});
