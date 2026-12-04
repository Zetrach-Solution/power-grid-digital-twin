import type { ReactNode } from "react";

/**
 * The frame's places (docs/design/spec-shell-control.md section 1): the top bar (40 px on a desktop, 46 below), the KPI strip (40 px; 50 below), the rail (56 px; 48 px as icons on a tablet; the bottom bar on a phone),
 * the status bar (24 px; drawn on a desktop only), and between them the main area, which holds the map with its toolbar and furniture, the inspector and the time card. A new function takes one of these
 * places; it never adds a ninth. What each place shows is passed in, so the text each one carries (served copy) is the caller's and is a required prop.
 */
/** The frame's rows by what is drawn: the key is the KPI strip then the status bar. Each class is written whole so the stylesheet builder sees it. */
const ROWS: Record<string, string> = {
  "11": "[grid-template-rows:46px_minmax(50px,auto)_minmax(0,1fr)_minmax(26px,auto)] desk:[grid-template-rows:40px_minmax(40px,auto)_minmax(0,1fr)_minmax(24px,auto)]",
  "10": "[grid-template-rows:46px_minmax(50px,auto)_minmax(0,1fr)_0px] desk:[grid-template-rows:40px_minmax(40px,auto)_minmax(0,1fr)_0px]",
  "01": "[grid-template-rows:46px_0px_minmax(0,1fr)_minmax(26px,auto)] desk:[grid-template-rows:40px_0px_minmax(0,1fr)_minmax(24px,auto)]",
  "00": "[grid-template-rows:46px_0px_minmax(0,1fr)_0px] desk:[grid-template-rows:40px_0px_minmax(0,1fr)_0px]",
};
const PHONE_ROWS = [
  "max-sm:[grid-template-rows:46px_auto_minmax(0,1fr)_0px_56px]",
  "max-sm:[grid-template-rows:46px_auto_minmax(0,1fr)_minmax(26px,auto)_56px]",
];

export function ControlFrame({
  theme,
  topBar,
  scopeBar,
  rail,
  main,
  statusBar,
}: {
  /** The theme on screen: dark by default (src/shell/theme.ts). */
  theme: "light" | "dark";
  topBar: ReactNode;
  /** The scope bar's content; absent, the place is not drawn and its row is closed (an empty band under the top bar reads as a fault). */
  scopeBar?: ReactNode;
  rail: ReactNode;
  main: ReactNode;
  /** The status bar's content; absent (under 1100, where the bar is not drawn), the place is closed. */
  statusBar?: ReactNode;
}) {
  return (
    <div
      className={`grid h-full w-full min-h-0 overflow-hidden bg-bg text-ink print:block print:h-auto print:overflow-visible [grid-template-areas:'top_top''rail_scope''rail_main''status_status'] [grid-template-columns:56px_minmax(0,1fr)] ${ROWS[`${scopeBar ? 1 : 0}${statusBar ? 1 : 0}`]} max-desk:[grid-template-columns:48px_minmax(0,1fr)] max-sm:[grid-template-areas:'top''scope''main''status''rail'] max-sm:[grid-template-columns:minmax(0,1fr)] ${PHONE_ROWS[statusBar ? 1 : 0]}`}
      data-testid="control-frame"
      data-look="control"
      data-theme={theme}
    >
      <header
        className="flex min-w-0 items-center border-b border-line bg-surface [grid-area:top] print:hidden"
        data-testid="frame-top-bar"
      >
        {topBar}
      </header>
      {scopeBar && (
        <div
          className="flex min-w-0 items-center border-b border-line bg-surface [grid-area:scope]"
          data-testid="frame-scope-bar"
        >
          {scopeBar}
        </div>
      )}
      <div className="flex min-h-0 [grid-area:rail] max-sm:[grid-area:rail] print:hidden" data-testid="frame-rail">
        {rail}
      </div>
      <main className="relative min-h-0 min-w-0 [grid-area:main] print:block" data-testid="frame-main">
        {main}
      </main>
      {statusBar && (
        <footer
          className="flex min-w-0 items-center border-t desk:h-6 border-line bg-surface [grid-area:status] print:hidden"
          data-testid="frame-status-bar"
        >
          {statusBar}
        </footer>
      )}
    </div>
  );
}
