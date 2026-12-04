import { DIRECTION_OF, useGrid, type Technology } from "./store";
import { useDirection } from "./useDirection";

/**
 * The technology chip that is on: the chosen one where it reads the direction on screen, else the default one for that direction (PV for reverse flow, a data centre for load) (the direction can also
 * change from the map's "show the other direction" jump, and a chip must never disagree with the direction).
 */
export function useTechnology(): Technology {
  const technology = useGrid((s) => s.technology);
  const direction = useDirection();
  return DIRECTION_OF[technology] === direction ? technology : direction === "load" ? "data-centre" : "pv";
}
