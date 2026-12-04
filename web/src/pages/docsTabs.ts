import { useTranslation } from "react-i18next";
import { useRegisterSources } from "@/data/hooks";
import { useAccuracyPanel } from "@/pages/ValidationPage";

/**
 * Which Documentation tabs are drawn, in one place, so the tab row and the Overview's links to them cannot disagree. A tab is drawn where its label row is served and its page
 * has content: About where the member row of what this is is served, Method where its label is. `validation` says whether Monitoring draws its Validation view (the build publishes the
 * accuracy panel), for the About text that names it.
 */
export function useDocsTabs() {
  const { i18n } = useTranslation();
  const accuracy = useAccuracyPanel();
  // The Sources and terms tab: its label row is served and the route answered with rows (signed-in callers only).
  const sourceRows = useRegisterSources().data;
  const exists = (k: string, ns: string) => i18n.exists(k, { ns });
  return {
    about: exists("Shell, navigation, about", "shell") && exists("About, what this is, text, member", "shell"),
    method: exists("Documentation, tab, method", "workbench"),
    validation: exists("Monitoring, tab, validation", "workbench") && accuracy !== undefined,
    sources: exists("Documentation, tab, sources and terms", "workbench") && !!sourceRows?.length,
    sourceRows,
  };
}
