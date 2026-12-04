import areaLabelsRaw from "@/map/area_labels.geojson?raw";
import type * as maplibregl from "maplibre-gl";
import { fontStack, NATIONAL_BELOW_ZOOM, tokenColour } from "./placeNames";

/**
 * The national-scale labels (docs/design/spec-place-name-layer.md, "National scale"): below zoom 6 the map names the ten utility areas, one label each, from the committed
 * file `src/map/area_labels.geojson` (the point of each) and the served copy rows "Map, area label, <area code>" (the words), and nothing else. They are drawn here, in a layer of their own above the deck canvas, with a halo, so that no service-area fill covers them.
 * From zoom 6 the names come from the place-name layer of the source's own density (placeNames.ts), and the basemap's own place names start at the same zoom.
 * The code says "area label" or "national label" and never a bare `anchor`, which in this project is the retired load-calibration anchor.
 */
/** The fewest names the national view shows, as long as that many are on the screen. Tokyo is first in the order. */
export const NATIONAL_LEAST = 3;
export const NATIONAL_TEXT_SIZE = 10.5;
/** The half side of the square taken for a selection mark: the focused station's ring is 10 px in radius with a 3 px ink stroke inside a 5 px casing, so its outer edge is 12.5 px from the point; a name keeps its padding clear of that. */
export const MARK_REACH = 13;
/** The gap between the city's point and its name, and the padding that keeps two names, or a name and a box, apart. */
const GAP = 12;
const PAD = 3;

export type Side = "E" | "W";

export interface AreaLabel {
  /** The area code, which is also the key of the label's copy row. */
  id: string;
  priority: number;
  position: [number, number];
  /** The side of the point the name is set on, fixed per area: away from the densest mesh. */
  side: Side;
}

interface Feature {
  properties: { id: string; priority: number; side: Side };
  geometry: { coordinates: [number, number] };
}

/** The ten areas in priority order (the Tokyo area first). The file is the one source of the positions: nothing here names an area. */
export const AREA_LABELS: AreaLabel[] = (JSON.parse(areaLabelsRaw) as { features: Feature[] }).features
  .map((f) => ({
    id: f.properties.id,
    priority: f.properties.priority,
    position: f.geometry.coordinates,
    side: f.properties.side,
  }))
  .sort((a, b) => a.priority - b.priority);

export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const meets = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
const inside = (a: Box, b: Box) => a.left >= b.left && a.top >= b.top && a.right <= b.right && a.bottom <= b.bottom;

/** The box of a name of `width` x `height` set on `side` of the screen point `at`, vertically centred on it. */
export function labelBox(at: [number, number], width: number, height: number, side: Side): Box {
  const left = side === "E" ? at[0] + GAP : at[0] - GAP - width;
  return { left, top: at[1] - height / 2, right: left + width, bottom: at[1] + height / 2 };
}

const grow = (b: Box, by: number): Box => ({
  left: b.left - by,
  top: b.top - by,
  right: b.right + by,
  bottom: b.bottom + by,
});
const flip = (s: Side): Side => (s === "E" ? "W" : "E");

export interface Candidate {
  city: AreaLabel;
  /** The city's point in the map's own pixels. */
  at: [number, number];
  width: number;
  height: number;
}

export interface Chosen {
  city: AreaLabel;
  side: Side;
  box: Box;
}

/**
 * Which names are drawn, in priority order. Each name tries its own side of the point, then the second side. A side is skipped where its box is outside the view, meets a selection
 * mark, or meets a name already drawn; if both sides are skipped the name is dropped (never shrunk). A side that is otherwise free but whose box meets a box the page keeps clear
 * (the search field, the legend, the credit) drops the name at once, without trying the second side. If fewer than `NATIONAL_LEAST` names remain, the names dropped for a kept-clear box
 * come back in priority order, still subject to the view, the marks and the names drawn but no longer to the kept-clear boxes: the national view is never left with fewer than
 * three names while that many fit on the map.
 */
export function chooseNationalLabels(
  candidates: Candidate[],
  view: Box,
  keepClear: Box[],
  marks: [number, number][],
): Chosen[] {
  const markBoxes = marks.map(([x, y]) => ({
    left: x - MARK_REACH,
    top: y - MARK_REACH,
    right: x + MARK_REACH,
    bottom: y + MARK_REACH,
  }));
  const order = [...candidates].sort((a, b) => a.city.priority - b.city.priority);
  const place = (c: Candidate, taken: Chosen[], respectKeepClear: boolean): Chosen | "clear" | null => {
    for (const side of [c.city.side, flip(c.city.side)]) {
      const box = labelBox(c.at, c.width, c.height, side);
      if (!inside(box, view)) continue;
      if (markBoxes.some((m) => meets(grow(box, PAD), m))) continue;
      if (taken.some((t) => meets(grow(box, PAD), t.box))) continue;
      if (respectKeepClear && keepClear.some((k) => meets(box, k))) return "clear";
      return { city: c.city, side, box };
    }
    return null;
  };
  const kept: Chosen[] = [];
  const clearDropped: Candidate[] = [];
  for (const c of order) {
    const r = place(c, kept, true);
    if (r === "clear") clearDropped.push(c);
    else if (r) kept.push(r);
  }
  for (const c of clearDropped) {
    if (kept.length >= NATIONAL_LEAST) break;
    const r = place(c, kept, false);
    if (r && r !== "clear") kept.push(r);
  }
  return kept.sort((a, b) => a.city.priority - b.city.priority);
}

export interface NationalLabelOptions {
  /** The words by area code, in the page language, from the served copy rows; a code with no row is not drawn (no row, no line). */
  names: () => Record<string, string>;
  /** The boxes of the page's own furniture over the map, in the map container's pixels (the search field, the legend, the credit). */
  keepClear: () => Box[];
  /** The selection marks' positions, as longitude and latitude. */
  marks: () => [number, number][];
}

export interface NationalLabels {
  refresh: () => void;
  remove: () => void;
}

/**
 * Starts the layer over `main`'s canvases: a box of its own that takes no pointer events and is hidden from assistive technology (the names are decoration; the station card names
 * the station). The areas' points are not drawn. It follows the camera, and is empty from zoom 6.
 */
export function attachNationalLabels(main: maplibregl.Map, options: NationalLabelOptions): NationalLabels {
  const container = document.createElement("div");
  container.setAttribute("aria-hidden", "true");
  container.setAttribute("data-testid", "national-labels");
  container.style.cssText = "position:absolute;inset:0;pointer-events:none;z-index:3;overflow:hidden";
  main.getContainer().appendChild(container);
  const labels = new Map<string, HTMLSpanElement>();
  for (const city of AREA_LABELS) {
    const span = document.createElement("span");
    span.setAttribute("data-testid", `national-label-${city.id}`);
    span.style.display = "none";
    container.appendChild(span);
    labels.set(city.id, span);
  }
  const sizes = new Map<string, [number, number]>();
  let sizedFor = "";
  const style = () => {
    // Muted ink, semibold, a little letter-spacing and a halo: a name on the ground, not a heading.
    const ink = tokenColour("--mute", "#5b6675", main.getContainer());
    const halo = tokenColour("--bg", "#f3f5f8", main.getContainer());
    for (const span of labels.values()) {
      span.style.cssText = `position:absolute;display:block;left:0;top:0;white-space:nowrap;font:600 ${NATIONAL_TEXT_SIZE}px/1.2 ${fontStack()};letter-spacing:0.08em;opacity:0.9;color:${ink};paint-order:stroke fill;-webkit-text-stroke:3px ${halo};text-shadow:none;visibility:hidden`;
    }
  };
  const refresh = () => {
    const names = options.names();
    const sig = JSON.stringify(names);
    if (main.getZoom() >= NATIONAL_BELOW_ZOOM) {
      for (const span of labels.values()) span.style.visibility = "hidden";
      return;
    }
    if (sizedFor !== sig) {
      style();
      for (const city of AREA_LABELS) {
        const span = labels.get(city.id)!;
        span.textContent = names[city.id] ?? "";
        sizes.set(city.id, [span.offsetWidth, span.offsetHeight]);
      }
      sizedFor = sig;
    }
    const w = main.getContainer().clientWidth;
    const h = main.getContainer().clientHeight;
    const candidates: Candidate[] = AREA_LABELS.filter((city) => names[city.id]).map((city) => {
      const p = main.project(city.position);
      const [width, height] = sizes.get(city.id) ?? [0, 0];
      return { city, at: [p.x, p.y] as [number, number], width, height };
    });
    const marks = options.marks().map((m) => {
      const p = main.project(m);
      return [p.x, p.y] as [number, number];
    });
    const chosen = chooseNationalLabels(
      candidates,
      { left: 0, top: 0, right: w, bottom: h },
      options.keepClear(),
      marks,
    );
    const byId = new Map(chosen.map((c) => [c.city.id, c]));
    for (const city of AREA_LABELS) {
      const span = labels.get(city.id)!;
      const c = byId.get(city.id);
      if (!c) {
        span.style.visibility = "hidden";
        continue;
      }
      span.style.transform = `translate(${Math.round(c.box.left)}px, ${Math.round(c.box.top)}px)`;
      span.style.visibility = "visible";
      span.dataset.side = c.side;
    }
    container.dataset.drawn = chosen.map((c) => c.city.id).join(",");
  };
  const resizeObserver = new ResizeObserver(refresh);
  resizeObserver.observe(main.getContainer());
  // The page's own boxes over the map open, close and move (the legend, the search results): the names are chosen again after the frame they change in. Changes inside this layer are ours.
  let queued = 0;
  const later = () => {
    if (queued) return;
    queued = requestAnimationFrame(() => {
      queued = 0;
      refresh();
    });
  };
  const watched = main.getContainer().parentElement;
  const mutations = new MutationObserver((list) => {
    if (list.some((m) => !container.contains(m.target))) later();
  });
  if (watched) mutations.observe(watched, { childList: true, subtree: true, attributes: true });
  main.on("move", refresh);
  main.on("resize", refresh);
  main.on("idle", refresh);
  refresh();
  return {
    refresh,
    remove: () => {
      resizeObserver.disconnect();
      mutations.disconnect();
      if (queued) cancelAnimationFrame(queued);
      main.off("move", refresh);
      main.off("resize", refresh);
      main.off("idle", refresh);
      container.remove();
    },
  };
}
