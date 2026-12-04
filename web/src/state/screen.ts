import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { create } from "zustand";
import { decodeScreen, encodeScreen, MAX_CONDITIONS, type Condition, type Mode } from "@/lib/screen";

/** The member's screen: its conditions (none until the member adds one; a condition screens nothing until its value is typed) and how they combine. */
interface ScreenState {
  conditions: Condition[];
  mode: Mode;
  set: (conditions: Condition[], mode?: Mode) => void;
  add: (c: Condition) => void;
  update: (index: number, c: Condition) => void;
  remove: (index: number) => void;
  setMode: (mode: Mode) => void;
  clear: () => void;
  /** Whether the conditions are open. Shared, so the phone's two places for the Screen button (the sheet's controls before a screen is set, its head after) open the same panel. */
  panel: boolean;
  setPanel: (open: boolean) => void;
}

export const useScreen = create<ScreenState>((set) => ({
  conditions: [],
  mode: "all",
  set: (conditions, mode) => set((s) => ({ conditions, mode: mode ?? s.mode })),
  add: (c) => set((s) => (s.conditions.length >= MAX_CONDITIONS ? s : { conditions: [...s.conditions, c] })),
  update: (index, c) => set((s) => ({ conditions: s.conditions.map((x, i) => (i === index ? c : x)) })),
  remove: (index) => set((s) => ({ conditions: s.conditions.filter((_, i) => i !== index) })),
  setMode: (mode) => set({ mode }),
  clear: () => set({ conditions: [], mode: "all" }),
  panel: false,
  setPanel: (panel) => set({ panel }),
}));

/**
 * Keeps the screen and the address's `screen` parameter in step: the address is read once on load, and the screen is written back as it changes. Every other parameter is left as it is.
 * Inactive, it does nothing, so a second place for the button does not read or write the address again.
 */
export function useScreenUrl(active = true) {
  const [params, setParams] = useSearchParams();
  const { conditions, mode, set } = useScreen();
  const read = useRef(false);
  // The commit that reads the address must not also write it, from the screen as it was before the read.
  const justRead = useRef(false);
  useEffect(() => {
    if (!active || read.current) return;
    read.current = true;
    const from = decodeScreen(params.get("screen"));
    if (from.conditions.length > 0) {
      justRead.current = true;
      set(from.conditions, from.mode);
    }
  }, [active, params, set]);
  useEffect(() => {
    if (!active || !read.current) return;
    if (justRead.current) {
      justRead.current = false;
      return;
    }
    const want = encodeScreen(conditions, mode);
    if ((params.get("screen") ?? "") === want) return;
    const next = new URLSearchParams(params);
    if (want) next.set("screen", want);
    else next.delete("screen");
    setParams(next, { replace: true });
  }, [active, conditions, mode, params, setParams]);
}
