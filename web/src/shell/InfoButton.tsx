import { Info, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { AboutPage } from "@/pages/AboutPage";
import { useDocsTabs } from "@/pages/docsTabs";
import { useBand } from "./band";

/**
 * The top bar's info button (docs/design/spec-shell-control.md section 3): the existing About content, as a popover under the button on a tablet and a desktop and as a sheet over the lower part
 * of the screen on a phone. Its foot is a link to the Documentation, named by the rail's own row. No row for the button's name, no button.
 */
export function InfoButton({ search }: { search: string }) {
  const { t, i18n } = useTranslation("workbench");
  const { sources, validation } = useDocsTabs();
  const phone = useBand() === "phone";
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const down = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", down);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("pointerdown", down);
    };
  }, [open]);
  if (!i18n.exists("Top bar, info, name", { ns: "workbench" })) return null;
  const name = t("Top bar, info, name");
  return (
    <span ref={root} className="relative flex" data-testid="info">
      <button
        type="button"
        className="inline-flex min-h-11 min-w-11 items-center justify-center desk:min-h-10 text-mute hover:text-ink focus-visible:outline focus-visible:outline-2"
        aria-label={name}
        title={name}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((v) => !v)}
        data-testid="info-button"
      >
        <Info className="h-[18px] w-[18px]" aria-hidden="true" />
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={name}
          className={
            phone
              ? "fixed inset-x-0 bottom-0 z-50 flex max-h-[75vh] flex-col rounded-t-lg border-t border-line bg-surface shadow-lg"
              : "absolute right-0 top-full z-50 mt-1 flex max-h-[70vh] w-[440px] flex-col rounded-card border border-line bg-surface shadow-float"
          }
          data-testid="info-popover"
          data-mode={phone ? "sheet" : "popover"}
        >
          <div className="flex shrink-0 items-center justify-end">
            <button
              type="button"
              className="inline-flex min-h-11 min-w-11 items-center justify-center text-mute hover:text-ink"
              aria-label={name}
              onClick={() => setOpen(false)}
              data-testid="info-close"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            <AboutPage sourcesTab={sources} validationTab={validation} />
          </div>
          <div className="shrink-0 border-t border-line px-4 py-2 text-sm">
            <Link
              className="font-medium underline underline-offset-2"
              to={{ pathname: "/docs", search }}
              onClick={() => setOpen(false)}
            >
              {t("Rail, docs")}
            </Link>
          </div>
        </div>
      )}
    </span>
  );
}
