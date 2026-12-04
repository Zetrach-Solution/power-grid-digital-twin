import { useTranslation } from "react-i18next";
import { useBundle } from "@/data/hooks";
import type { Lang } from "@/data/types";
import { useGrid } from "@/state/store";

/** The breadcrumb's label for the scope: the chosen areas' names, or "all areas" at the national scope. */
export function useScopeLabel(): string {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const bundle = useBundle().data;
  const areas = useGrid((s) => s.areas);
  if (areas.length === 0) return t("Download, file scope, all areas", { ns: "headroom" });
  return new Intl.ListFormat(lang, { style: "long", type: "conjunction" }).format(
    areas.map((a) => bundle?.areaNames[a]?.[lang] ?? a),
  );
}
