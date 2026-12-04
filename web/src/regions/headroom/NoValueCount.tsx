import { useTranslation } from "react-i18next";
import type { Lang, MapCounts } from "@/data/types";
import { nf } from "@/lib/time";

/**
 * The reverse-flow map's count of substations with no value, in the PM's row. Both figures are the map response's own `counts` (units and units without a value),
 * the same served set the finding strip counts, so the legend and the strip cannot disagree. Until the build publishes the counts the line is absent, not a placeholder.
 */
export function NoValueCount({ counts, lang }: { counts: MapCounts | undefined; lang: Lang }) {
  const { t, i18n } = useTranslation("headroom");
  if (!counts) return null;
  // The key's own line names its side and its denominator and does not change with the count, so it has no singular row.
  const key = "Legend, no value, generation side";
  if (i18n.exists(key, { ns: "workbench-controls" }))
    return (
      <p className="mt-0.5 text-mute" data-testid="legend-no-value-count">
        {t(key, { ns: "workbench-controls", excluded: nf(counts.withoutValue, lang), total: nf(counts.units, lang) })}
      </p>
    );
  if (!i18n.exists("No value, count", { ns: "headroom" })) return null;
  return (
    <p className="mt-0.5 text-mute" data-testid="legend-no-value-count">
      {t("No value, count", {
        excluded: nf(counts.withoutValue, lang),
        total: nf(counts.units, lang),
        count: counts.withoutValue,
      })}
    </p>
  );
}
