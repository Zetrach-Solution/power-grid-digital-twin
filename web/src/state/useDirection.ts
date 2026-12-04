import { useBundle } from "@/data/hooks";
import type { HeadroomKind } from "@/data/types";
import { useGrid } from "./store";

/**
 * The headroom direction on screen. The audience decides which directions exist (the data side serves them): a direction the audience is not served,
 * such as load on a member build, is never shown even if the address asks for it.
 */
export function useDirection(): HeadroomKind {
  const kinds = useBundle().data?.headroomKinds ?? ["reverse"];
  const direction = useGrid((s) => s.direction);
  return kinds.includes(direction) ? direction : (kinds[0] ?? "reverse");
}
