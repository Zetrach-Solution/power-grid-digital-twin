import { create } from "zustand";

/** Where the map's toolbar is, measured: its width, and where it ends from the top of the map (the bar and, while a mark is set, the strip attached under it). What the map places beside or below the toolbar, the search above all, follows these. */
export const useToolbarBox = create<{
  bottom: number;
  width: number;
  set: (box: { bottom: number; width: number }) => void;
}>((set) => ({ bottom: 0, width: 0, set: ({ bottom, width }) => set({ bottom, width }) }));
