import { useTranslation } from "react-i18next";

/**
 * The Method page's section on the map's colours: the legend's colour-steps sentence under the PM's heading. Drawn only where both rows are served, so a bundle newer than its copy
 * shows no heading with a hole and no "[missing copy]" text.
 */
export function MapColoursSection() {
  const { t, i18n } = useTranslation("workbench");
  const { t: tc } = useTranslation("workbench-controls");
  if (!i18n.exists("Method, map colours, heading", { ns: "workbench" })) return null;
  if (!i18n.exists("Legend, finer near zero", { ns: "workbench-controls" })) return null;
  return (
    <section id="map-colours" className="space-y-2" data-testid="method-colours">
      <h3 className="text-base font-semibold">{t("Method, map colours, heading")}</h3>
      <p className="text-sm leading-relaxed" data-testid="method-row">
        {tc("Legend, finer near zero")}
      </p>
    </section>
  );
}
