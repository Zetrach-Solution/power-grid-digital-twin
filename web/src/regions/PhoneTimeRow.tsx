import { Pause, Play, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { MonthBar } from "./TimeWindow";
import { useTimeLabel } from "@/lib/useTimeLabel";
import { cn } from "@/lib/utils";
import { isWholeYear, useGrid } from "@/state/store";
import { usePlayback } from "@/state/usePlayback";

/**
 * The phone sheet's time row (docs/design/spec-shell-control.md section 8): play and pause, the month bar (the year's months and the window's track, with the cursor marked on it), and the hour.
 * It is the shared time control kept within reach at the sheet's peek; the full time panel (the grain, the slider, the window's label) opens in place under this row on a
 * tap of the hour. A drag across the bar sets the window as the time card's bar does, and while a window is set the row carries the way back to the whole year. It runs
 * the player while it is mounted, and the full panel opened under it leaves out its own play, hour and text reset (TimeInSheet).
 */
export function PhoneTimeRow({
  compact = false,
  expanded,
  onToggle,
}: {
  compact?: boolean;
  /** On the phone's sheet: whether the full time panel is open under this row, and the tap on the hour that opens and closes it. */
  expanded?: boolean;
  onToggle?: () => void;
}) {
  const { t } = useTranslation("workbench-controls");
  const { timeWindow, playing, resetTimeWindow, setPlaying } = useGrid();
  const { value } = useTimeLabel();
  const whole = isWholeYear(timeWindow);
  usePlayback();
  const round = cn("inline-flex shrink-0 items-center justify-center rounded-full", compact ? "h-8 w-8" : "h-11 w-11");
  return (
    <div className="flex items-center gap-2 px-3" data-testid="phone-time-row" data-peek-end="">
      <button
        type="button"
        className={cn(round, "bg-accent text-accent-ink disabled:opacity-40")}
        aria-label={playing ? t("Pause button") : t("Playback button")}
        aria-pressed={playing}
        onClick={() => setPlaying(!playing)}
        data-testid="phone-play"
      >
        {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
      </button>
      <div className="min-w-0 flex-1">
        <MonthBar every={3} marker />
      </div>
      {onToggle ? (
        <button
          type="button"
          className="min-h-11 w-24 shrink-0 text-right font-mono text-xs font-semibold leading-tight"
          aria-expanded={expanded}
          onClick={onToggle}
          data-testid="phone-hour"
        >
          {value}
        </button>
      ) : (
        <span
          className="w-24 shrink-0 text-right font-mono text-xs font-semibold leading-tight"
          data-testid="phone-hour"
        >
          {value}
        </span>
      )}
      {/* The way back to the whole year, only while a window is set (Designer, Zetrach-Solution/power-grid-dt-history#1538, ruling 3): a 44 px target with the reset row as its name and no text. In the
          compact peek the drawn circle stays the row's size and the target reaches past it, so the peek keeps its height. */}
      {!whole && (
        <button
          type="button"
          className={cn("inline-flex h-11 w-11 shrink-0 items-center justify-center", compact && "-my-1.5")}
          aria-label={t("Window, reset")}
          onClick={resetTimeWindow}
          data-testid="phone-window-reset"
        >
          <span className={cn(round, "border border-line bg-surface text-ink")}>
            <X className="h-4 w-4" aria-hidden="true" />
          </span>
        </button>
      )}
    </div>
  );
}
