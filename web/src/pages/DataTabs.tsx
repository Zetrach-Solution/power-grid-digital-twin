// Layer: web (presentation). Single source: the copy rows "Data, tab, download" (workbench) and `Shell, navigation, register` (shell); the routes are App.tsx's.
import { useTranslation } from "react-i18next";
import { NavLink, useLocation, useMatch } from "react-router-dom";
import { langFromSearch } from "@/i18n";
import { cn } from "@/lib/utils";

/** Which of the Data section's two tabs are drawn: Download needs its tab row and the page's own rows; Register needs its tab row. */
export function useDataTabs(): { download: boolean; register: boolean } {
  const { i18n } = useTranslation("workbench");
  const lang = i18n.language;
  const served = (key: string, ns: string) => i18n.getResource(lang, ns, key) !== undefined;
  return {
    download: served("Data, tab, download", "workbench") && served("Datasets, count", "workbench"),
    register: served("Shell, navigation, register", "shell"),
  };
}

const TAB =
  "relative inline-flex h-9 items-center border-b-2 px-2.5 text-xs before:absolute before:inset-x-0 before:top-0 before:-bottom-2.5 before:content-['']";

/**
 * The Data section's tabs: Download (/data, the published datasets) and Register (/data/stations, the station grid). Each is a route, so a link opens on its tab, and the grid is
 * always one press away from the datasets. Only a tab whose rows are served is drawn; the language is carried over, the page's own filters are not.
 */
export function DataTabs() {
  const { t } = useTranslation("workbench");
  const { search } = useLocation();
  const tabs = useDataTabs();
  const onDownload = useMatch("/data") !== null;
  if (!tabs.download && !tabs.register) return null;
  const keep = new URLSearchParams({ lang: langFromSearch(search) }).toString();
  const tab = (to: string, label: string, id: string, selected: boolean) => (
    <NavLink
      to={{ pathname: to, search: keep }}
      end
      role="tab"
      aria-selected={selected}
      className={({ isActive }) =>
        cn(TAB, isActive ? "border-mute font-semibold text-ink" : "border-transparent text-mute")
      }
      data-testid={`data-tab-${id}`}
    >
      {label}
    </NavLink>
  );
  return (
    <div role="tablist" className="flex shrink-0 gap-1 border-b border-line px-4 md:px-6" data-testid="data-tabs">
      {tabs.download && tab("/data", t("Data, tab, download"), "download", onDownload)}
      {tabs.register &&
        tab("/data/stations", t("Shell, navigation, register", { ns: "shell" }), "register", !onDownload)}
    </div>
  );
}
