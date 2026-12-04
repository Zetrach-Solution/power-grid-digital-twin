import { useContext, useState } from "react";
import { useTranslation } from "react-i18next";
import { useReachedShare } from "@/data/hooks";
import type { Lang } from "@/data/types";
import { useSizeMarks } from "@/regions/headroom/useSizeMarks";
import { parseSize } from "@/lib/sizeMark";
import { nf } from "@/lib/time";
import { cn } from "@/lib/utils";
import { StripContext, strip } from "./ToolbarSlot";
import { useSizeMark } from "@/state/sizeMark";
import { useDirection } from "@/state/useDirection";

const SIDE = { reverse: "generation side", load: "demand side" } as const;
const rows = (side: string) =>
  [
    "Size mark, heading",
    "Size mark, heading, set",
    "Size mark, size",
    "Size mark, size, hint",
    "Size mark, clear",
    `Size mark, side, ${side}`,
    "Size mark, statement",
    `Size mark, count, ${side}`,
    "Size mark, caveat",
    "Size mark, no value",
    ...(side === "demand side" ? (["Basis marker, published flow"] as const) : []),
  ] as const;

/**
 * The size mark in the toolbar (spec section 5a). A member types a size in MW and every substation whose stored headroom on the side in view is at least that size gets a ring: nothing is marked until
 * a size is typed, there is no default, no pass or fail colour, and no list or order. While a mark is set, the side row, the statement and the caveat are visible in an opaque strip under the
 * toolbar; the control's panel holds the field, the count and the clear. Drawn only where all its rows for the side in view are served.
 */
export function SizeMarkControl() {
  const { t, i18n } = useTranslation("headroom");
  const lang = i18n.language as Lang;
  const side = SIDE[useDirection()];
  const share = useReachedShare();
  const marks = useSizeMarks();
  const size = useSizeMark((s) => s.size);
  const setSize = useSizeMark((s) => s.set);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const slot = useContext(StripContext);
  if (!rows(side).every((k) => i18n.exists(k, { ns: "headroom" })) || share === undefined) return null;
  const typed = text.trim() === "" ? "" : parseSize(text) === null ? "invalid" : "ok";
  const apply = (v: string) => {
    setText(v);
    setSize(parseSize(v));
  };
  return (
    <div className="md:relative" data-testid="size-mark">
      <button
        type="button"
        className={cn(
          "inline-flex min-h-11 items-center px-2 text-sm hover:text-ink desk:min-h-8",
          size !== null ? "font-medium text-ink" : "text-mute",
        )}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        data-testid="size-mark-button"
      >
        {size !== null ? t("Size mark, heading, set", { size: String(size) }) : t("Size mark, heading")}
      </button>
      {open && (
        <div
          className="absolute left-0 top-full z-20 mt-1 w-72 max-w-[calc(100vw-1.5rem)] space-y-2 rounded-ctl border border-line bg-surface p-3 text-xs shadow-float"
          data-testid="size-mark-panel"
        >
          <label className="block">
            <span className="block text-[11px] text-mute">{t("Size mark, size")}</span>
            <input
              type="text"
              inputMode="decimal"
              value={text}
              onChange={(e) => apply(e.target.value)}
              aria-invalid={typed === "invalid"}
              aria-describedby="size-mark-hint"
              className="mt-0.5 min-h-11 w-full rounded-ctl border border-line bg-bg px-2 text-sm desk:min-h-9"
              data-testid="size-mark-input"
            />
          </label>
          <p id="size-mark-hint" className={cn("text-[11px]", typed === "invalid" ? "text-ink" : "text-mute")}>
            {t("Size mark, size, hint")}
          </p>
          {marks && size !== null && (
            <p data-testid="size-mark-count">
              {t(`Size mark, count, ${side}`, {
                marked: nf(marks.marked, lang),
                total: nf(marks.total, lang),
                count: marks.marked,
              })}
            </p>
          )}
          <p className="text-mute">{t("Size mark, no value")}</p>
          <button
            type="button"
            className="inline-flex min-h-11 items-center underline desk:min-h-9"
            onClick={() => {
              apply("");
              setOpen(false);
            }}
            data-testid="size-mark-clear"
          >
            {t("Size mark, clear")}
          </button>
        </div>
      )}
      {size !== null &&
        strip(
          slot,
          <div
            className="space-y-0.5 rounded-ctl border border-line bg-surface p-2 text-[11px] leading-snug shadow-float"
            style={open ? { visibility: "hidden" } : undefined}
            data-testid="size-mark-strip"
          >
            <p className="font-medium">{t(`Size mark, side, ${side}`)}</p>
            <p>{t("Size mark, statement", { size: String(size), share })}</p>
            {/* The load side rests on a published flow (the ruling's condition 5): the basis marker stands with the side's name. */}
            {side === "demand side" && (
              <p className="text-mute" data-testid="size-mark-basis">
                {t("Basis marker, published flow")}
              </p>
            )}
            <p className="text-mute">{t("Size mark, caveat")}</p>
          </div>,
        )}
    </div>
  );
}
