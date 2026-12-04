import { Skeleton } from "@/components/Skeleton";
import { ControlFrame } from "./ControlFrame";
import { defaultWidth } from "./inspectorSize";
import { useShellTheme } from "./theme";

/**
 * The frame before anything has been asked of the server (docs/design/spec-shell-control.md section 11, layer 1): the bars, the rail, an empty map ground and the inspector's section outlines in
 * `surface-2`, painted from the app shell alone. It carries no word, because the words are served copy that has not arrived, and no number. It is a live status marked busy, never a bare ellipsis.
 */
export function FrameSkeleton() {
  const [theme] = useShellTheme();
  return (
    <div
      className="h-full w-full bg-bg"
      data-look="control"
      data-theme={theme}
      role="status"
      aria-busy="true"
      data-testid="frame-skeleton"
    >
      <ControlFrame
        theme={theme}
        topBar={<Skeleton className="mx-3 h-4 w-40" />}
        rail={
          <div className="flex grow flex-col items-center gap-4 border-r border-line bg-surface py-4 max-sm:flex-row max-sm:justify-around max-sm:border-r-0 max-sm:border-t max-sm:py-2">
            {/* The loaded rail has five entries on a phone and the skeleton draws as many; a wider screen keeps four. */}
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className={i === 4 ? "h-8 w-8 sm:hidden" : "h-8 w-8"} />
            ))}
          </div>
        }
        main={
          <div className="flex h-full min-h-0">
            <div className="min-w-0 flex-1 bg-surface-2/40" data-testid="frame-skeleton-map" />
            <aside
              className="flex shrink-0 flex-col gap-3 border-l border-line bg-surface p-3 max-desk:hidden"
              // The width the loaded inspector has by default (20% of the window, 280 to 392 px), so the map does not move when the page arrives.
              style={{ width: defaultWidth(typeof window === "undefined" ? 1440 : window.innerWidth) }}
              data-testid="frame-skeleton-aside"
            >
              {[24, 40, 32, 48].map((h) => (
                <Skeleton key={h} className="w-full" style={{ height: h * 2 }} />
              ))}
            </aside>
          </div>
        }
        statusBar={<Skeleton className="mx-3 h-3 w-72" />}
      />
    </div>
  );
}
