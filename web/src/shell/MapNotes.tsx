import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Where the map's notes go: in the legend's body on every width (rows named "Not drawn on the map"). Null until the place has drawn; the setter is the place's own ref.
 */
export const MapNotesTarget = createContext<{
  notes: HTMLElement | null;
  setNotes: (el: HTMLElement | null) => void;
}>({
  notes: null,
  setNotes: () => undefined,
});

/**
 * The notes about stations the map does not draw (no service area, no recorded location). Rows in the legend's body on every width, so they cost the map no height and
 * a phone's sheet no row.
 */
export function MapNotesHere({ children }: { children: ReactNode }) {
  const target = useContext(MapNotesTarget).notes;
  return target ? createPortal(children, target) : <>{children}</>;
}
