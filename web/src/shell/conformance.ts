import { Fragment, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { OverlayRequest } from "./overlay";
import type { NotationTokens, SharedState, View, ViewData } from "./contract";

/** The data the conformance test gives a view: headroom that varies in register order, so any highlight or sum by value would show. */
export interface ConformanceData extends ViewData {
  units: readonly { key: string; headroom: number }[];
}

const REGISTER_ORDER = ["unit-a", "unit-b", "unit-c"] as const;
// Not monotone in the register order, and their sum (135) is not any single value.
const HEADROOM = [5, 90, 40] as const;
const SUM = 135;
const MEAN = 45;

/** Whether a number is written in the text as a number of its own (not as part of a longer one). */
const shows = (text: string, n: number) => new RegExp(String.raw`(^|[^\d.])${n}(\.0+)?([^\d]|$)`).test(text);

export const conformanceData: ConformanceData = {
  datums: HEADROOM.map((value) => ({ value, basis: "estimate" as const, grain: "station", denominator: 3 })),
  units: REGISTER_ORDER.map((key, i) => ({ key, headroom: HEADROOM[i]! })),
};

export const conformanceShared: SharedState = {
  scope: "japan",
  hour: 0,
  mode: "hour",
  playing: false,
  lens: "station",
  layer: "headroom",
  side: "reverse",
  theme: "light",
  locale: "en",
};

export const conformanceTokens: NotationTokens = {
  id: "default",
  palette: {},
  lines: {},
  symbols: {},
  units: { power: "MW" },
  typeScale: {},
};

/**
 * Spec-pluggable-views.md section 3, rule 4, on one view: given data in which headroom varies, the rendering has no sum or mean and no best mark, label or colour (a view may order
 * by a headroom value, with the key line of decision 0044, and shows no rank number). A view marks each unit it draws with `data-unit="<key>"`; a class that differs by value is a
 * highlight. Returns what is wrong; an empty list is a pass.
 */
export function headroomConformance(view: View<never, never>): string[] {
  const render = view.render as unknown as (input: unknown) => ReactNode;
  const markup = renderToStaticMarkup(
    render({
      data: conformanceData,
      shared: conformanceShared,
      tokens: conformanceTokens,
      params: {},
      box: { width: 320, height: 240, dense: false },
      events: {},
    }) as ReactElement,
  );
  const wrong: string[] = [];
  const units = [...markup.matchAll(/<[^>]*data-unit="([^"]*)"[^>]*>/g)];
  const text = markup.replace(/<[^>]*>/g, " ");
  const classes = new Set(units.map((m) => /class="([^"]*)"/.exec(m[0])?.[1] ?? ""));
  if (classes.size > 1) wrong.push("units are not drawn alike: a class differs by value");
  if (/data-rank|data-highlight|aria-selected="true"|\bno\.\s?1\b|\bbest\b|\btop\s?(n|\d+)\b/i.test(markup))
    wrong.push("the rendering shows a rank number or a best mark");
  if (shows(text, SUM) || shows(text, MEAN))
    wrong.push("the rendering shows the sum or the mean of the headroom values");
  return wrong;
}

type Handler = (e: unknown) => void;

/** An event that answers anything: every property is itself callable and chainable, so a handler that reads `currentTarget.parentElement` or calls a method on it does not throw. */
function anything(): unknown {
  const target = function () {
    return undefined;
  };
  return new Proxy(target, {
    get: (_t, key) => (key === Symbol.toPrimitive ? () => "" : anything()),
    apply: () => anything(),
  });
}

/**
 * Every event handler in what a view renders, found by expanding the tree as React would: host elements give their `on*` props, a function component is called with its props
 * and its result expanded, a memo or forwardRef is unwrapped, a fragment gives its children. Anything that cannot be expanded (a class component, a component that needs
 * a hook, an unknown element type) is listed in `unreadable`, and the test then fails: it does not read as "no overlay".
 */
function handlers(node: ReactNode, out: { found: Handler[]; unreadable: string[] }): void {
  if (Array.isArray(node)) return node.forEach((n) => handlers(n, out));
  if (!isValidElement(node)) return;
  const props = node.props as Record<string, unknown>;
  const type = node.type as unknown;
  if (typeof type === "string") {
    for (const [k, v] of Object.entries(props))
      if (/^on[A-Z]/.test(k) && typeof v === "function") out.found.push(v as Handler);
    return handlers(props.children as ReactNode, out);
  }
  if (type === Fragment) return handlers(props.children as ReactNode, out);
  const obj = type as { type?: unknown; render?: unknown } | null;
  const inner =
    typeof type === "function"
      ? type
      : typeof obj?.type === "function"
        ? obj.type
        : typeof obj?.render === "function"
          ? obj.render
          : null;
  const name = (typeof type === "function" && (type as { name?: string }).name) || "a component";
  if (!inner || (inner as { prototype?: { isReactComponent?: unknown } }).prototype?.isReactComponent) {
    out.unreadable.push(name);
    return;
  }
  try {
    handlers((inner as (p: unknown, r?: unknown) => ReactNode)(props, null), out);
  } catch {
    out.unreadable.push(name);
  }
}

/**
 * The overlay rule, on one view: an overlay whose content prints a figure must declare it (`datums`), or the frame cannot check its basis, grain and denominator.
 * The view's overlays are opened by calling every event handler its rendering has (nested components expanded, any `on*` prop, an event that answers anything); the content each
 * asks for is rendered, and a digit in it with no datum declared is wrong. A view this cannot read fails with "cannot inspect", so an unreadable view is never taken for a clean one.
 * Returns what is wrong; an empty list is a pass.
 */
export function overlayConformance(view: View<never, never>): string[] {
  const requests: OverlayRequest[] = [];
  const render = view.render as unknown as (input: unknown) => ReactNode;
  const tree = render({
    data: conformanceData,
    shared: conformanceShared,
    tokens: conformanceTokens,
    params: {},
    box: { width: 320, height: 240, dense: false },
    events: { overlay: (r: OverlayRequest | null) => r && requests.push(r) },
  });
  const out = { found: [] as Handler[], unreadable: [] as string[] };
  handlers(tree, out);
  const wrong: string[] = out.unreadable.map((n) => `cannot inspect ${n}: it cannot be expanded without a DOM`);
  for (const open of out.found) {
    try {
      open(anything());
    } catch {
      wrong.push("cannot inspect an event handler: it threw when called");
    }
  }
  for (const r of requests) {
    const text = renderToStaticMarkup(r.content as ReactElement).replace(/<[^>]*>/g, " ");
    if (/\d/.test(text) && (r.datums ?? []).length === 0)
      wrong.push(`overlay ${r.id} prints a figure and declares no datum for it`);
  }
  return wrong;
}
