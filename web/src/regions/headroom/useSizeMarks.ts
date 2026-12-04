import { useMemo } from "react";
import { useBundle, useHeadroomMap } from "@/data/hooks";
import { sizeMarks, type SizeMarks } from "@/lib/sizeMark";
import { useSizeMark } from "@/state/sizeMark";
import { useGrid } from "@/state/store";
import { useDirection } from "@/state/useDirection";

/** The size mark on the map in view: the flags the map rings and the two counts the control states, for the side shown and the chosen areas (the current selection). */
export function useSizeMarks(): SizeMarks | undefined {
  const direction = useDirection();
  const map = useHeadroomMap(direction).data;
  const units = useBundle().data?.units;
  const areas = useGrid((s) => s.areas);
  const size = useSizeMark((s) => s.size);
  return useMemo(
    () =>
      map && units
        ? sizeMarks(map.values, size, (i) => areas.length === 0 || areas.includes(units[i]?.area ?? ""))
        : undefined,
    [map, units, areas, size],
  );
}
