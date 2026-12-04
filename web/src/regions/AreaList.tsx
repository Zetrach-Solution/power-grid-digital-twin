import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useBundle } from "@/data/hooks";
import type { Lang } from "@/data/types";
import { checkBox, listRow } from "@/lib/controlStyles";
import { cn } from "@/lib/utils";
import { useBand } from "@/shell/band";
import { useGrid } from "@/state/store";

/** The area filter: "All areas" and one row per utility area, each a checkbox in a 28 px row; none chosen means all. */
export function AreaList() {
  const { t, i18n } = useTranslation("workbench-controls");
  const phone = useBand() === "phone";
  const lang = i18n.language as Lang;
  const bundle = useBundle();
  const { areas, clearAreas } = useGrid();
  const names = bundle.data?.areaNames ?? {};
  const list = bundle.data?.areas ?? [];
  const total = list.length;
  // The ticks mirror what is counted: no area chosen means every area is counted (every row is ticked); some chosen leaves "All areas" indeterminate. Never zero counted.
  const every = areas.length === 0 || areas.length === total;
  const part = !every;
  const on = (a: string) => every || areas.includes(a);
  const all = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (all.current) all.current.indeterminate = part;
  }, [part]);
  const toggle = (a: string) => {
    const now = every ? list : areas;
    const next = now.includes(a) ? now.filter((x) => x !== a) : [...now, a];
    if (next.length === 0) return;
    if (next.length === total) clearAreas();
    else useGrid.setState({ areas: list.filter((x) => next.includes(x)) });
  };
  // Two columns of five where the inspector's content is 356 px or wider (its own width, 380 px with the padding), one in the 360 px drawer and always one on the phone's sheet.
  return (
    <div className="border-y border-line" role="group" aria-label={t("Areas, heading")} data-testid="area-list">
      <label className={listRow}>
        <input
          type="checkbox"
          className={checkBox}
          ref={all}
          checked={every}
          disabled={every}
          onChange={clearAreas}
          data-testid="area-all"
        />
        {t("Areas, all")}
      </label>
      {/* The areas run in register order (north to south), never by value. */}
      <div
        className="border-t border-line"
        style={phone ? undefined : { columnWidth: "160px", columnCount: 2, columnGap: "12px" }}
      >
        {list.map((a) => (
          <label key={a} className={cn(listRow, "break-inside-avoid")}>
            <input
              type="checkbox"
              className={checkBox}
              checked={on(a)}
              disabled={on(a) && !every && areas.length === 1}
              onChange={() => toggle(a)}
              data-testid={`area-${a}`}
            />
            <span className="min-w-0 truncate">{names[a]?.[lang] ?? a}</span>
          </label>
        ))}
      </div>
    </div>
  );
}
