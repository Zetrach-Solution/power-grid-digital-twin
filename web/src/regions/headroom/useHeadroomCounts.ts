import { useMemo } from "react";
import { useBundle, useHeadroomMap } from "@/data/hooks";
import type { MapCounts } from "@/data/types";
import { useGrid } from "@/state/store";
import { useDirection } from "@/state/useDirection";

/**
 * The count the key and the scope bar state: country-wide the served map's own `counts`; with areas chosen, the units of those areas among the map's values (both are the register
 * stations of the sealed run), so a national count never stands under an area name.
 */
export function useHeadroomCounts(): MapCounts | undefined {
  const direction = useDirection();
  const map = useHeadroomMap(direction);
  const { areas } = useGrid();
  const units = useBundle().data?.units;
  return useMemo(() => {
    const served = map.data?.counts;
    if (areas.length === 0 || !map.data || !units) return served;
    let n = 0;
    let none = 0;
    units.forEach((u, i) => {
      if (!areas.includes(u.area)) return;
      n++;
      if (Number.isNaN(map.data!.values[i] ?? Number.NaN)) none++;
    });
    return { units: n, withValue: n - none, withoutValue: none, byReason: {} };
  }, [map.data, areas, units]);
}
