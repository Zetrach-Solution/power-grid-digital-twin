import type { ReactNode } from "react";
import type { OverlayRequest } from "./overlay";

/**
 * The view contract of docs/design/spec-pluggable-views.md. The shell owns data, selection, the time cursor and the fixed furniture; a view only draws the body of a slot.
 * A view is a pure function of typed input; it fetches nothing, keeps nothing and writes to no shared state: it emits an event and the shell decides.
 */

/** The slots (spec section 2). Adding one is a spec change; the list is closed here so a typo is a compile error. */
export const SLOTS = [
  "rail",
  "map.canvas",
  "map.toolbar",
  "map.legend",
  "inspector.section.headline",
  "inspector.section.hour",
  "inspector.section.extremes",
  "inspector.section.year",
  "inspector.section.related",
  "inspector.section.summary",
  "inspector.section.trend",
  "inspector.section.children",
  "time.panel",
  "status.bar",
] as const;
export type SlotId = (typeof SLOTS)[number];

/** What a figure is: an estimate, derived from estimates, or measured where a measurement exists. */
export type Basis = "estimate" | "derived" | "measured";
const BASES: readonly Basis[] = ["estimate", "derived", "measured"];

/**
 * A served figure with its meaning attached: its basis, its grain and its denominator. A figure that arrives without one of them is not drawn as a number
 * (spec section 3, rule 3): the slot shows its empty state.
 */
export interface Datum<T = number> {
  value: T;
  basis: Basis;
  /** What one value is of: an hour, a day, a station, a municipality. */
  grain: string;
  /** The count the figure is a part of, as served. */
  denominator: number;
}

/** True when the datum carries all three parts of its meaning. */
export function hasMeaning(d: Partial<Datum<unknown>> | null | undefined): d is Datum<unknown> {
  return (
    !!d &&
    d.basis !== undefined &&
    BASES.includes(d.basis) &&
    typeof d.grain === "string" &&
    d.grain !== "" &&
    typeof d.denominator === "number" &&
    Number.isFinite(d.denominator) &&
    d.denominator > 0
  );
}

/** The shared state a view may read. The shell moves every part of it; a view asks through an event. */
export interface SharedState {
  scope: string;
  hour: number;
  /** The time cursor's step and whether it is playing: shell-owned, like the hour (spec-shell-control.md section 9). */
  mode: "hour" | "day" | "month";
  playing: boolean;
  lens: string;
  layer: "net" | "pv" | "demand" | "headroom";
  side: "load" | "reverse" | null;
  theme: "light" | "dark";
  locale: "en" | "ja";
}

/** The requests a view may make of the shell. Requests, never writes. */
export interface ViewEvents {
  select?: (key: string | null) => void;
  hover?: (key: string | null) => void;
  setHour?: (hour: number) => void;
  setMode?: (mode: "hour" | "day" | "month") => void;
  play?: (playing: boolean) => void;
  /** Asks the frame to draw an overlay (a popover or a tooltip) outside the slot's body, or null to close it. */
  overlay?: (request: OverlayRequest | null) => void;
  setScope?: (scope: string) => void;
}

/** What a view needs the shell to fetch, as the API's own operations. */
export interface DataRequest {
  op: string;
}

/** How a figure is drawn by convention (spec section 5): data, not code. The default set is the CSS tokens; another set overrides named tokens only. */
export interface NotationTokens {
  id: string;
  palette: Readonly<Record<string, string>>;
  lines: Readonly<Record<string, { width: number; dash?: string }>>;
  symbols: Readonly<Record<string, number>>;
  units: Readonly<Record<string, string>>;
  typeScale: Readonly<Record<string, number>>;
}

/** What every slot's data carries: the figures it will draw, each with its meaning. The shell checks them before the view is called. */
export interface ViewData {
  datums: readonly Partial<Datum<unknown>>[];
}

export interface ViewInput<D, P> {
  data: D;
  shared: SharedState;
  tokens: NotationTokens;
  params: P;
  /** The slot's box and a density hint. A view never reads the window. */
  box: { width: number; height: number; dense: boolean };
  events: ViewEvents;
}

export interface View<D extends ViewData = ViewData, P = unknown> {
  slot: SlotId;
  /** Stable; a version lives in a tag, never in the id. */
  id: string;
  needs: readonly DataRequest[];
  render: (input: ViewInput<D, P>) => ReactNode;
}
