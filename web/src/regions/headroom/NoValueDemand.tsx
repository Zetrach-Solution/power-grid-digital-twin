import { useTranslation } from "react-i18next";
import type { Lang, MapCounts } from "@/data/types";
import { reasonLines } from "@/lib/noValueReasons";
import { nf } from "@/lib/time";

/**
 * The demand-side map's count of substations with no value, and why, from the map response's own `counts` (the data side counts them from the lists the map is drawn
 * from, so they agree with it). Where the reason lines would not add up to the count (an unknown or unexplained reason, a missing row) only the count shows; absent counts or a missing count row show nothing.
 */
export function NoValueDemand({ counts, lang }: { counts: MapCounts | undefined; lang: Lang }) {
  const { t, i18n } = useTranslation("headroom");
  // No row, no line: until the copy is loaded the page shows nothing here, not a key or a placeholder.
  const own = "Legend, no value, demand side";
  const hasOwn = i18n.exists(own, { ns: "workbench-controls" });
  if (!counts || (!hasOwn && !i18n.exists("No value, count, demand side", { ns: "headroom" }))) return null;
  const lines = reasonLines(counts, (code) => i18n.exists(`No value, why, ${code}`, { ns: "headroom" })) ?? [];
  return (
    <div className="mt-0.5 w-56 text-mute" data-testid="legend-no-value-count">
      <p>
        {hasOwn
          ? t(own, { ns: "workbench-controls", excluded: nf(counts.withoutValue, lang), total: nf(counts.units, lang) })
          : t("No value, count, demand side", {
              excluded: nf(counts.withoutValue, lang),
              total: nf(counts.units, lang),
              count: counts.withoutValue,
            })}
      </p>
      {lines.length > 0 && (
        <ul className="mt-0.5 space-y-0.5" data-testid="legend-no-value-why">
          {lines.map((l) => (
            <li key={l.code}>{t(`No value, why, ${l.code}`, { n: nf(l.n, lang) })}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
