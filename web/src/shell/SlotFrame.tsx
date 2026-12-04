import { Component, useState, type ReactNode } from "react";
import { OverlayPortal } from "./OverlayPortal";
import type { OverlayRequest } from "./overlay";
import {
  hasMeaning,
  type NotationTokens,
  type SharedState,
  type SlotId,
  type View,
  type ViewData,
  type ViewEvents,
  type ViewInput,
} from "./contract";

/** A claim line the shell draws in a slot's frame. A view cannot add, move or drop it (spec section 1). */
export interface Furniture {
  /** Lines the frame draws above the body (a legend's lens line, a headline card's chips), so the frame, not the view, places each line. */
  before?: readonly string[];
  /** Lines under the body. */
  after: readonly string[];
  link?: { href: string; label: string };
}

export class Boundary extends Component<
  { children: ReactNode; fallback: ReactNode; onError: (e: unknown) => void },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: unknown) {
    this.props.onError(error);
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** The view is called inside the boundary, as a component, so that a throw in it is caught there and not in the frame that holds it. */
function Draw<D extends ViewData, P>({ view, input }: { view: View<D, P>; input: ViewInput<D, P> }) {
  return <>{view.render(input)}</>;
}

/**
 * One slot: the shell draws the frame and the furniture text, the view fills the body only (spec-pluggable-views.md section 1).
 * - The furniture is outside the body and is drawn whatever the view does, throws or is replaced.
 * - The body is a contained box: a view cannot position over the frame, and what it draws is clipped to the slot.
 * - A view that throws, or data with a figure that has no basis, grain or denominator, shows the slot's empty state and nothing else changes.
 */
export function SlotFrame<D extends ViewData, P>({
  slot,
  view,
  data,
  shared,
  tokens,
  params,
  events,
  box,
  furniture,
  emptyText,
  onError,
  className,
}: {
  slot: SlotId;
  view: View<D, P>;
  data: D;
  shared: SharedState;
  tokens: NotationTokens;
  params: P;
  events: ViewEvents;
  box: { width: number; height: number; dense: boolean };
  furniture: Furniture;
  /** The slot's empty state: served copy, chosen by the shell. */
  emptyText: string;
  /** The operator's log; the member sees only the empty state. */
  onError: (message: string) => void;
  className?: string;
}) {
  const [overlay, setOverlay] = useState<OverlayRequest | null>(null);
  const empty = (
    <p data-testid="slot-empty" className="p-3 text-sm text-mute">
      {emptyText}
    </p>
  );
  const drawable = data.datums.every((d) => hasMeaning(d));
  return (
    <section data-slot={slot} data-view={view.id} className={className ?? "flex min-h-0 flex-col"}>
      {furniture.before && furniture.before.length > 0 && (
        <div
          data-slot-furniture-before
          className="relative z-[60] shrink-0 bg-surface px-3 pt-2 text-[11.5px] leading-4 text-mute"
        >
          {furniture.before.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      )}
      <div data-slot-body className="relative isolate min-h-0 flex-1 overflow-hidden [contain:layout_paint_style]">
        {drawable ? (
          <Boundary
            key={view.id}
            fallback={empty}
            onError={(e) => onError(`views: ${slot}/${view.id} threw: ${e instanceof Error ? e.message : String(e)}`)}
          >
            <Draw
              view={view}
              input={{ data, shared, tokens, params, box, events: { ...events, overlay: setOverlay } }}
            />
          </Boundary>
        ) : (
          empty
        )}
      </div>
      <div
        data-slot-furniture
        className="relative z-[60] shrink-0 bg-surface px-3 pb-2 text-[11.5px] leading-4 text-mute"
      >
        {furniture.after.map((line) => (
          <p key={line}>{line}</p>
        ))}
        {furniture.link && (
          <a className="underline" href={furniture.link.href}>
            {furniture.link.label}
          </a>
        )}
      </div>
      {overlay && (
        <OverlayPortal
          request={overlay}
          onClose={() => setOverlay(null)}
          emptyText={emptyText}
          onError={(e) =>
            onError(
              `views: ${slot}/${view.id} overlay ${overlay.id} threw: ${e instanceof Error ? e.message : String(e)}`,
            )
          }
        />
      )}
    </section>
  );
}
