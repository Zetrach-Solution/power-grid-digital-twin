import { create } from "zustand";

/** The size the member typed for the size mark, in MW, or null: nothing is marked until a size is typed, and there is no default. */
export const useSizeMark = create<{ size: number | null; set: (size: number | null) => void }>((set) => ({
  size: null,
  set: (size) => set({ size }),
}));
