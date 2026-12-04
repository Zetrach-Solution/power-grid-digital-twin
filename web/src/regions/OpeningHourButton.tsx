import { Sunrise } from "lucide-react";
import { useContext, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { useBundle } from "@/data/hooks";
import type { Lang } from "@/data/types";
import { hourParts } from "@/lib/time";
import { TimeInSheet } from "./timeInSheet";
import { useGrid } from "@/state/store";

/**
 * The opening hour, on the time card (docs/design/spec-one-fact-one-place.md, the Designer's spec on Zetrach-Solution/power-grid-dt-history#1588): one icon button after the hour label. It is marked current while the cursor
 * is at the opening hour; away from it a press moves the cursor back there and leaves any time window as it is. Its tooltip opens by hover, focus and tap, and closes on Escape with the focus on the button.
 * No row for the button's name, no button.
 */
export function OpeningHourButton() {
  const { t, i18n } = useTranslation("grid-web");
  const lang = i18n.language as Lang;
  const opening = useBundle().data?.opening;
  const cursor = useGrid((s) => s.cursor);
  const setCursor = useGrid((s) => s.setCursor);
  // The time card lies at the bottom of the map, so its tip opens upward; in the phone's sheet it opens downward, into the panel.
  const inSheet = useContext(TimeInSheet);
  const [open, setOpen] = useState(false);
  // The tip is fixed over the page: the time card scrolls and would cut it.
  const [at, setAtRect] = useState<{ left: number; top?: number; bottom?: number }>({ left: 0 });
  // The tip is drawn in the body, outside the element that carries the theme and the look, so it carries them itself.
  const [look, setLook] = useState<{ theme?: string; look?: string }>({});
  const show = () => {
    const r = button.current?.getBoundingClientRect();
    if (r)
      setAtRect({
        left: Math.max(8, Math.min(r.left, window.innerWidth - 264)),
        ...(inSheet ? { top: r.bottom + 4 } : { bottom: window.innerHeight - r.top + 4 }),
      });
    const host = button.current?.closest<HTMLElement>("[data-theme]");
    setLook({ theme: host?.dataset.theme ?? document.documentElement.dataset.theme, look: host?.dataset.look });
    setOpen(true);
  };
  const root = useRef<HTMLSpanElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // The tip takes this Escape: the phone's sheet, which returns to its peek on Escape, listens on the window and does not hear it.
      e.stopPropagation();
      setOpen(false);
      button.current?.focus();
    };
    const down = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", down);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("pointerdown", down);
    };
  }, [open]);
  if (!opening || !i18n.exists("Opening, button", { ns: "grid-web" })) return null;
  const hour = opening.hour.hour;
  const here = cursor === hour;
  const opened = hourParts(hour, lang);
  const view = hourParts(cursor, lang);
  const tip = here
    ? t("Opening, short")
    : t("Opening, after the cursor moves", {
        date: opened.date,
        hh: opened.hh,
        reason: t(opening.hour.labelKey),
        view_date: view.date,
        view_hh: view.hh,
      });
  const name = t("Opening, button");
  return (
    <span
      ref={root}
      className="relative inline-flex"
      onMouseEnter={show}
      onMouseLeave={() => setOpen(false)}
      data-testid="opening-hour"
    >
      <button
        ref={button}
        type="button"
        className={`inline-flex h-11 w-11 items-center justify-center rounded-full focus-visible:outline focus-visible:outline-2 sm:h-7 sm:w-7 ${here ? "text-surface" : "text-mute hover:text-ink"}`}
        aria-label={name}
        aria-pressed={here}
        aria-describedby={open ? "opening-hour-tip" : here ? undefined : "opening-hour-return"}
        onFocus={show}
        onBlur={() => setOpen(false)}
        onClick={() => {
          if (!here) setCursor(hour);
          show();
        }}
        data-testid="opening-hour-button"
      >
        {/* The drawn circle is 28 px; on a phone the button around it is the 44 px target. */}
        <span
          className={`inline-flex h-7 w-7 items-center justify-center rounded-full border border-line ${here ? "bg-accent" : ""}`}
        >
          <Sunrise className="h-4 w-4" aria-hidden="true" />
        </span>
      </button>
      {!here && (
        <span id="opening-hour-return" className="sr-only">
          {t("Opening, return")}
        </span>
      )}
      {open &&
        createPortal(
          <span
            id="opening-hour-tip"
            role="tooltip"
            className="fixed z-50 w-64 rounded-card border border-line bg-surface px-3 py-1.5 text-xs font-normal leading-snug text-ink shadow-float"
            style={at}
            data-theme={look.theme}
            data-look={look.look}
            data-testid="opening-hour-tip"
          >
            {tip}
          </span>,
          document.body,
        )}
    </span>
  );
}
