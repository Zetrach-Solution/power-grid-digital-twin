import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";

/**
 * The loading pattern. A first load of a map or a panel shows the shape of what is coming, not a word and not a spinner: a block per region,
 * pulsing slowly (still, under reduced motion). A spinner is for an action the person started (a download, a save), never for a first load.
 * The words "Loading…" are read by a screen reader only; the region says it is busy. Unstyled beyond the tokens: the look comes with the design tokens.
 */
export function Skeleton({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return (
    <div
      aria-hidden="true"
      style={style}
      className={cn("animate-pulse rounded-ctl bg-surface-2 motion-reduce:animate-none", className)}
    />
  );
}

/** A region that has not arrived yet: it is a live status, busy, with the loading words for a screen reader. */
function Busy({ className, testId, children }: { className?: string; testId: string; children: React.ReactNode }) {
  const { t } = useTranslation("shell");
  return (
    <div role="status" aria-busy="true" className={className} data-testid={testId}>
      <span className="sr-only">{t("Shell, loading")}</span>
      {children}
    </div>
  );
}

/** The map before its data and geometry arrive: one block over the map's whole area, with the key's place marked. */
export function MapSkeleton({ slow }: { slow?: { line: string; retry: string; onRetry: () => void } }) {
  return (
    <Busy className="relative h-full w-full bg-sea p-3" testId="map-loading">
      <Skeleton className="h-11 w-64 max-w-full" />
      <Skeleton className="absolute bottom-3 left-3 h-24 w-40" />
      {/* A load still unfinished at 20 s: one line in its place, with a button that retries that load only. It names no cause and no time. */}
      {slow && (
        <div
          className="absolute inset-x-3 top-1/2 flex -translate-y-1/2 flex-col items-center gap-2 text-sm"
          data-testid="slow-start"
        >
          <p>{slow.line}</p>
          <button
            type="button"
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-ctl border border-line bg-surface px-4 font-medium"
            onClick={slow.onRetry}
            data-testid="slow-start-retry"
          >
            {slow.retry}
          </button>
        </div>
      )}
    </Busy>
  );
}

/** A side or bottom panel before its data arrives: a title and a few lines. */
export function PanelSkeleton({ lines = 4 }: { lines?: number }) {
  return (
    <Busy className="flex flex-col gap-2 p-3" testId="panel-loading">
      <Skeleton className="h-5 w-1/2" />
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className={cn("h-3", i % 2 ? "w-3/4" : "w-full")} />
      ))}
    </Busy>
  );
}
