import { useMemo } from "react";
import { EChartBox } from "@/components/EChartBox";
import type { Lang } from "@/data/types";
import { dailyBand } from "@/lib/yearBand";
import { yearProfileOption } from "@/lib/yearProfileOption";

/**
 * The year profile of docs/design/spec-shell-control.md section 8: the daily minimum to maximum as a tinted band with the daily median as a line, on a labelled value axis, and a ringed
 * point at the lowest hour. It draws no peak mark, no maximum label and no project-size line (the option is built in `yearProfileOption`, where that is read). It adds a view; the duration
 * curve and the day chart stay. It is drawn by the chart library, loaded when the card first shows (Zetrach-Solution/power-grid-dt-history#1513).
 */
export function YearProfile({
  values,
  lowestHour,
  label,
  lang,
}: {
  values: Float32Array;
  lowestHour: number;
  label: string;
  lang: Lang;
}) {
  const band = useMemo(() => dailyBand(values), [values]);
  const lowValue = values[lowestHour] ?? 0;
  return (
    <div data-testid="year-profile-frame" data-lowest-hour={String(lowestHour)}>
      <EChartBox
        build={(colours) => yearProfileOption({ band, lowestHour, lowValue, lang, colours })}
        deps={[band, lowestHour, lowValue, lang]}
        label={label}
        height={85}
        testId="year-profile"
      />
    </div>
  );
}
