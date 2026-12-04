import { BookOpen, LayoutDashboard, Map, Table2, type LucideIcon } from "lucide-react";

/** The product's modules, in the order a buyer works: look, understand why, check, take away, read. A name is an approved copy row, in the namespace stated here. */
export interface ModuleDef {
  path: string;
  ns: "workbench" | "headroom" | "shell";
  nameKey: string;
  /** The rail's mark, shown where the navigation is 52 px wide; the name is then its accessible name and tooltip. */
  icon: LucideIcon;
  /** The rail and the Overview show an entry only where its page has content: nothing in the navigation opens an unfinished page. */
  hasContent: boolean;
}

export const MODULES: ModuleDef[] = [
  { path: "/", ns: "workbench", nameKey: "Navigation, overview", icon: LayoutDashboard, hasContent: true },
  { path: "/map", ns: "workbench", nameKey: "Navigation, net-flow analysis", icon: Map, hasContent: true },
  // The Data entry holds the published datasets (/data), and the station grid that browses the register (/data/stations).
  { path: "/data", ns: "workbench", nameKey: "Navigation, data", icon: Table2, hasContent: true },
  // Documentation has one tab with content, the Method tab; the sources, the about text and the validation account join when their rows exist.
  { path: "/docs", ns: "workbench", nameKey: "Navigation, documentation", icon: BookOpen, hasContent: true },
];

/**
 * Routes that used to be entries, and where a saved link to one now goes (the query, language included, is kept). `/about` and `/docs` go to the About tab, the
 * landing tab of Documentation; `/validation` goes to the Method tab, with the validation-pending line; `/docs/validation` goes to Monitoring's Validation view.
 */
export const REDIRECTS: Record<string, string> = {
  "/pv": "/map?layer=pv&series=pv",
  "/balance": "/map?layer=net",
  "/headroom": "/map?layer=headroom",
  "/canvas/headroom": "/map?layer=headroom",
  "/canvas/map": "/map?layer=net",
  "/register": "/data/stations",
  "/validation": "/docs/method?note=validation-pending",
  // The validation account left Documentation for Monitoring (docs/design/spec-monitoring.md).
  "/docs/validation": "/monitoring/validation",
  "/about": "/docs/about",
  "/docs": "/docs/about",
};
