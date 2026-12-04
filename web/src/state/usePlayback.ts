import { useEffect } from "react";
import { nextPlayHour, useGrid } from "./store";

/** One step of playback, in milliseconds. */
export const PLAY_STEP_MS = 160;

/**
 * Runs playback while `playing` is on: one hour a step, looping inside the time window (from its last hour back to its first). Mounted by the one time control
 * on screen, so the cursor advances once per step.
 */
export function usePlayback(active = true) {
  const playing = useGrid((s) => s.playing);
  useEffect(() => {
    if (!playing || !active) return;
    const id = window.setInterval(() => {
      const s = useGrid.getState();
      s.setCursor(nextPlayHour(s.cursor, s.timeWindow));
    }, PLAY_STEP_MS);
    return () => window.clearInterval(id);
  }, [playing, active]);
}
