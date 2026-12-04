import { useTranslation } from "react-i18next";
import { useBundle } from "@/data/hooks";
import type { HeadroomKind } from "@/data/types";
import { segment } from "@/lib/controlStyles";
import { cn } from "@/lib/utils";
import { useGrid } from "@/state/store";
import { useDirection } from "@/state/useDirection";

const TYPES: { kind: HeadroomKind; key: string }[] = [
  { kind: "reverse", key: "Strip, cell, added generation" },
  { kind: "load", key: "Strip, cell, added load" },
];

/**
 * The resource type in the map toolbar (docs/design/spec-one-fact-one-place.md section 4): a segmented control with one entry for each type the data serves, in the strip's words. A type the
 * data does not serve is not drawn, and a new one joins as an entry with no change of layout. It changes the side in view, as the strip's cells do.
 */
export function ResourceTypeControl() {
  const { t, i18n } = useTranslation("headroom");
  const kinds = useBundle().data?.headroomKinds ?? [];
  const direction = useDirection();
  const setDirection = useGrid((s) => s.setDirection);
  const served = TYPES.filter((x) => kinds.includes(x.kind) && i18n.exists(x.key, { ns: "headroom" }));
  if (served.length < 2) return null;
  return (
    <div
      className="flex"
      role="radiogroup"
      aria-label={i18n.exists("Technology, heading", { ns: "headroom" }) ? t("Technology, heading") : undefined}
      data-testid="resource-type"
    >
      {served.map((x) => (
        <button
          key={x.kind}
          type="button"
          role="radio"
          aria-checked={direction === x.kind}
          className={cn(segment(direction === x.kind), "whitespace-nowrap")}
          onClick={() => setDirection(x.kind)}
          data-testid={`resource-${x.kind}`}
        >
          {t(x.key)}
        </button>
      ))}
    </div>
  );
}
