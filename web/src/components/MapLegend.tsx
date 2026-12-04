import { ChevronDown, ChevronUp } from "lucide-react";
import { useContext, useState, useSyncExternalStore, type ReactNode } from "react";
import { MapNotesTarget } from "@/shell/MapNotes";
import { useTranslation } from "react-i18next";
import { LangLink } from "@/components/LangLink";
import { MODULES } from "@/modules";
import { cn } from "@/lib/utils";

/** One mark the map can draw: a sample at legend size, a short row for the open key, and the full words behind "All symbols". */
export interface LegendMark {
  id: string;
  /** Whether the map draws it at the current zoom and filter. Only marks in view are listed in the open key; "All symbols" lists every one. */
  inView: boolean;
  sample: ReactNode;
  /** The full words (the sentence, the count), from the same copy rows as the station's tooltip: shown behind "All symbols". */
  text: ReactNode;
  /** The short row the open key lists for a mark in view: a few words, no sentence. Without it the mark's full words are listed. */
  short?: ReactNode;
  /** Extra content on the row, such as a toggle. */
  action?: ReactNode;
}

/** What a framed area keeps clear on the legend's side of a wide map: the key's width (the box is 14rem wide, open or closed), its 8 px offset and a 12 px gap. */
export const LEGEND_CLEAR = 14 * 16 + 8 + 12;

// Whether the key is open lasts for the session and is the same on both maps: one value, shared, kept in sessionStorage where the browser lets it.
const STORAGE_KEY = "pgdt.legend.choice";
let stored: boolean | undefined = (() => {
  try {
    const v = sessionStorage.getItem(STORAGE_KEY);
    return v === "1" ? true : v === "0" ? false : undefined;
  } catch {
    return undefined;
  }
})();
const listeners = new Set<() => void>();
const choose = (open: boolean) => {
  stored = open;
  try {
    sessionStorage.setItem(STORAGE_KEY, open ? "1" : "0");
  } catch {
    /* the choice then lasts until the page is reloaded */
  }
  listeners.forEach((l) => l());
};
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

/**
 * The map's legend (the Designer's call on issue 1297). Closed it is one small pill: the key word, a chevron and a swatch of the colour scale, no numbers. Open it is the scale
 * (title, ramp, end labels), then one short row per mark in view; the full sentences sit behind "All symbols". Closed on a first visit everywhere, so it never covers the stations; a
 * person's choice lasts for the session and is the same on both maps. Its content stays in the DOM either way.
 */
export function MapLegend({
  title,
  layer,
  chip,
  swatch,
  marks = [],
  children,
}: {
  title: string;
  /** The layer the key explains: the closed chip names it ("Net flow legend"), so it reads as a control and not as decoration. */
  layer: "net" | "headroom";
  /** A small map (a phone, or a map under 340 px tall): the open key is a sheet above the map's bottom edge, never over the search box. */
  chip: boolean;
  /** A 40 px strip of the colour scale for the closed pill. */
  swatch?: ReactNode;
  marks?: LegendMark[];
  children: ReactNode;
}) {
  const { t, i18n } = useTranslation("workbench-controls");
  const chosen = useSyncExternalStore(
    subscribe,
    () => stored,
    () => undefined,
  );
  // Closed until the person opens it.
  const open = chosen ?? false;
  const [all, setAll] = useState(false);
  const { setNotes } = useContext(MapNotesTarget);
  const inView = marks.filter((m) => m.inView);
  const shown = all ? marks : inView;
  const hasAll = marks.length > 0 && i18n.exists("Legend, all symbols", { ns: "workbench-controls" });
  // The method link is drawn only once the Method tab has content and its row is served: no link to a page that is not there.
  const hasMethod =
    MODULES.some((m) => m.path === "/docs" && m.hasContent) &&
    i18n.exists("Legend, method link", { ns: "workbench-controls" });
  const Chevron = open ? ChevronDown : ChevronUp;
  return (
    <div
      className={cn(
        "pointer-events-none absolute z-20 text-[11px]",
        // A small map's layer is the whole pane, so the open key can stand as a sheet at the bottom; a wide map's key is a box at the bottom-left.
        chip ? "inset-0" : "bottom-[calc(0.5rem+var(--map-lift,0px))] left-2 w-[14rem] max-w-[14rem]",
      )}
      data-testid="map-legend"
    >
      <div
        className={cn(
          "pointer-events-none",
          chip && "absolute inset-x-2 bottom-10",
          chip && open && "flex max-h-[55%] flex-col",
        )}
      >
        <div
          className={cn(
            "pointer-events-none rounded-md bg-surface/95 shadow-float",
            !open && "hidden",
            chip && "pointer-events-auto min-h-0 max-h-full overflow-y-auto",
          )}
          data-testid="legend-body"
        >
          <div className="px-2 py-1">
            {/* The title and the ramp's figures stay in the page for a screen reader even where the key is closed. */}
            <div className="font-medium">{title}</div>
            <div>{children}</div>
            {/* On a phone the map's notes about stations it does not draw are rows here (the legend chip's count includes them), not a block in the sheet. */}
            <div ref={setNotes} className="mt-1 space-y-1 text-mute empty:hidden" data-testid="legend-notes" />
            {shown.length > 0 && (
              <ul className="mt-1 space-y-1" data-testid="legend-marks" data-all={all ? "true" : "false"}>
                {shown.map((m) => (
                  <li
                    key={m.id}
                    className="flex items-start gap-1.5"
                    data-testid={`legend-mark-${m.id}`}
                    data-in-view={m.inView}
                  >
                    <span aria-hidden="true" className="mt-0.5 flex w-5 shrink-0 justify-center">
                      {m.sample}
                    </span>
                    <div className="min-w-0">{all ? m.text : (m.short ?? m.text)}</div>
                    {m.action}
                  </li>
                ))}
              </ul>
            )}
            {(hasAll || hasMethod) && (
              <div className="-mb-1 mt-1 flex flex-wrap items-center gap-x-4">
                {hasAll && (
                  <button
                    type="button"
                    className="pointer-events-auto relative flex h-6 items-center font-medium underline-offset-2 before:absolute before:inset-x-0 before:-inset-y-2.5 before:content-[''] hover:underline"
                    data-hit="44"
                    aria-expanded={all}
                    onClick={() => setAll(!all)}
                    data-testid="legend-all-symbols"
                  >
                    {t("Legend, all symbols")}
                  </button>
                )}
                {hasMethod && (
                  <LangLink
                    to="/docs/method#map-colours"
                    className="pointer-events-auto relative flex h-6 items-center font-medium underline underline-offset-2 before:absolute before:inset-x-0 before:-inset-y-2.5 before:content-['']"
                    data-hit="44"
                    data-testid="legend-method-link"
                  >
                    {t("Legend, method link")}
                  </LangLink>
                )}
              </div>
            )}
          </div>
        </div>
        {/* The pill: always there. Closed it is the whole key; open it is the key's collapse control. */}
        <button
          type="button"
          className={cn(
            "pointer-events-auto relative mt-5 flex h-11 shrink-0 items-center desk:h-8 gap-2 rounded-md bg-surface/95 px-3 font-medium shadow-float",
            // The tap area is 44 px: the pill is drawn 32 px and its hit area reaches past it above and below.
            "before:absolute before:inset-x-0 before:-inset-y-1.5 before:content-['']",
          )}
          aria-expanded={open}
          onClick={() => choose(!open)}
          data-testid="legend-toggle"
          data-hit="44"
        >
          <span>{layer === "net" ? t("Legend, heading, net flow") : t("Legend, heading, headroom")}</span>
          <Chevron className="h-3.5 w-3.5" aria-hidden="true" />
          {!open && swatch}
        </button>
      </div>
    </div>
  );
}
