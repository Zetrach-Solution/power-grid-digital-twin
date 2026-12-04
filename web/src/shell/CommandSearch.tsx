import { useLocation } from "react-router-dom";
import { MapSearch } from "@/components/MapSearch";
import { useBundle, useServiceAreas } from "@/data/hooks";
import { placement } from "@/lib/geo";
import { useMapCommand } from "@/state/mapCommand";
import { useGrid } from "@/state/store";

/**
 * The top bar's search (docs/design/spec-shell-control.md section 3): one field for a substation, a place or a municipality by name or code. A result selects the station and flies the map to
 * it; on the headroom map a municipality lists its substations and fits them. It writes to the map through `useMapCommand`; the map on the page runs the command.
 */
export function CommandSearch() {
  const bundle = useBundle().data;
  const geometry = useServiceAreas(bundle?.serviceAreasHref);
  const { search } = useLocation();
  const { select, setPlace } = useGrid();
  const { fly, fit } = useMapCommand.getState();
  const units = bundle?.units ?? [];
  const place = bundle && geometry.data ? placement(units, geometry.data) : undefined;
  const headroom = new URLSearchParams(search).get("layer") === "headroom";
  return (
    <MapSearch
      bar
      stack={false}
      units={units}
      notOnMap={(u) => place !== undefined && !place.polygons.has(units.indexOf(u))}
      onPick={(u) => {
        select(u.key);
        if (u.centre) fly(u.centre);
      }}
      onPickMunicipality={
        headroom
          ? (us) => {
              // The panel lists the municipality's substations until one is chosen (a municipality is not a station).
              const name = us[0]?.municipality;
              if (name) setPlace({ name, keys: us.map((u) => u.key) });
              const at = us.flatMap((u) => (u.centre ? [u.centre] : []));
              if (at.length === 0) return;
              const west = Math.min(...at.map((c) => c[0]));
              const east = Math.max(...at.map((c) => c[0]));
              const south = Math.min(...at.map((c) => c[1]));
              const north = Math.max(...at.map((c) => c[1]));
              // One station, or several on one spot, has no extent to fit: look at it.
              if (west === east && south === north) fly([west, south]);
              else fit([west, south, east, north]);
            }
          : undefined
      }
    />
  );
}
