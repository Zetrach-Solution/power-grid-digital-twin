import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { InfoPopover } from "./InfoPopover";

type Exists = { exists: (k: string, o: { ns: string }) => boolean };

/** The claim stands on its own row. The info button needs its name and its explanation, and the Method link needs its label; each is drawn only where its rows are served (spec-one-fact-one-place.md, section 3, status bar). */
export const STATUS_ROWS = {
  claim: [["Status bar, claim", "workbench"]],
  info: [
    ["Status bar, claim, about", "workbench"],
    ["Status bar, claim, detail", "workbench"],
  ],
  link: [["Footer, method link", "workbench"]],
} as const;

const served = (i18n: Exists, rows: readonly (readonly [string, string])[]) =>
  rows.every(([k, ns]) => i18n.exists(k, { ns }));

export const statusBarServed = (i18n: Exists) => served(i18n, STATUS_ROWS.claim);

/**
 * The claim: "Estimates · hourly values are not validated" with its info button, which opens only the explanation of the claim. It is the one status item that never drops. The bar draws it
 * on a desktop; under 1100, where the bar is not drawn, the sheet or the drawer draws it once.
 */
export function StatusClaim({ side = "top" }: { side?: "top" | "bottom" }) {
  const { t, i18n } = useTranslation("workbench");
  if (!statusBarServed(i18n)) return null;
  return (
    <span className="inline-flex items-center gap-0.5" data-testid="status-claim">
      <span>{t("Status bar, claim")}</span>
      {served(i18n, STATUS_ROWS.info) && (
        <InfoPopover name={t("Status bar, claim, about")} side={side} testId="status-claim-info">
          <p>{t("Status bar, claim, detail")}</p>
        </InfoPopover>
      )}
    </span>
  );
}

/** The status bar (24 px; docs/design/spec-one-fact-one-place.md section 3): the claim with its info button, and the link to how the estimates are made. Drawn on a desktop only. */
export function StatusBar({ search }: { search: string }) {
  const { t, i18n } = useTranslation("workbench");
  if (!statusBarServed(i18n)) return null;
  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-x-3 px-3 text-[11px] leading-4 text-mute"
      data-testid="status-bar"
    >
      <StatusClaim />
      {served(i18n, STATUS_ROWS.link) && (
        <Link
          className="ml-auto inline-flex h-6 shrink-0 items-center font-medium text-ink underline underline-offset-2"
          to={{ pathname: "/docs/method", search }}
        >
          {t("Footer, method link")}
        </Link>
      )}
    </div>
  );
}
