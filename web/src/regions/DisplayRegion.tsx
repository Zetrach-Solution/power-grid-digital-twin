import { DerivedViews } from "@/components/DerivedViews";
import { TimeDockChart } from "@/components/TimeDockChart";
import { useBundle } from "@/data/hooks";
import { useDerivedViewsHere, useDockChartHere } from "@/regions/TimeRegion";
import { useGrid } from "@/state/store";

/**
 * The selection's series where the time dock has no room for them (Zetrach-Solution/power-grid-dt-history#1805): below 1100 px, or in a short window, the dock is the time bar alone, so its chart stands here, in the details
 * panel's series section, and where the dock has no room for the derived views, they follow it, one under another. Each is drawn once. Nothing is drawn while nothing is selected, or for a
 * substation with no series (the selection section says so).
 */
export function DisplayRegion() {
  const bundle = useBundle();
  const focus = useGrid((s) => s.focus);
  const chartHere = !useDockChartHere();
  const derivedHere = !useDerivedViewsHere();
  const focused = focus ? bundle.data?.units.find((u) => u.key === focus) : undefined;
  if (!focused || !focused.hasSeries || !(chartHere || derivedHere)) return null;
  return (
    <div className="flex flex-col gap-3 p-3" data-testid="display-region">
      {chartHere && <TimeDockChart height={130} />}
      {derivedHere && <DerivedViews layout="column" />}
    </div>
  );
}
