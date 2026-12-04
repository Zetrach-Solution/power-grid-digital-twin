import { PanelRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { useBand } from "./band";

/** The rows the button needs (the product manager's); with either missing, nothing is drawn. */
export const DETAILS_ROWS = [
  ["Toolbar, details panel", "workbench"],
  ["Toolbar, details panel, name", "workbench"],
] as const;

/**
 * The tablet's way to the inspector at all times (docs/design/spec-shell-control.md section 8): a button at the right end of the map toolbar that opens the drawer, with the national scope's content when
 * nothing is selected. A desktop has the dock always open and a phone has the sheet always present, so the button is drawn on a tablet only.
 */
export function DetailsButton({ open, onClick }: { open: boolean; onClick: () => void }) {
  const { t, i18n } = useTranslation("workbench");
  const band = useBand();
  if (band !== "tablet" || !DETAILS_ROWS.every(([k, ns]) => i18n.exists(k, { ns }))) return null;
  return (
    <button
      type="button"
      className={cn(
        "inline-flex min-h-11 items-center gap-1.5 rounded-ctl border px-3 text-sm",
        open ? "border-accent" : "border-line",
      )}
      aria-label={t("Toolbar, details panel, name")}
      aria-expanded={open}
      onClick={onClick}
      data-testid="details-button"
    >
      <PanelRight className="h-4 w-4" aria-hidden="true" />
      {t("Toolbar, details panel")}
    </button>
  );
}
