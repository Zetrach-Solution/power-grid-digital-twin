import { SLOTS, type SlotId, type View, type ViewData } from "./contract";

/** Per deployment, not per member session: which registered view fills a slot. An unknown or non-conforming choice falls back to the default. */
export interface RegistryConfig {
  views?: Partial<Record<SlotId, string>>;
}

/** A version or a state in a name (decision 0026): versions live in tags and changelogs. */
const VERSIONED = /(?:^|[-_.])(?:v\d+[a-z]?|new|old|final|copy)(?:$|[-_.])/i;

/**
 * The registry of spec-pluggable-views.md section 4: each slot has one default view, and an alternative registers under the same contract and is chosen by configuration,
 * never by a code branch. What is wrong with a choice goes to the operator's log (`log`), never to the member.
 */
export function createRegistry(defaults: Partial<Record<SlotId, string>>, log: (message: string) => void) {
  // A registered view is stored with the data type erased: the shell hands each slot the data its default view declared.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const views = new Map<string, View<any, any>>();
  const key = (slot: SlotId, id: string) => `${slot}/${id}`;

  /** Why a view does not conform, or null when it does. */
  const problem = (view: View<ViewData, unknown> | View<never, never>): string | null => {
    if (!SLOTS.includes(view.slot)) return `slot "${String(view.slot)}" is not a slot`;
    if (!view.id) return "it has no id";
    if (VERSIONED.test(view.id)) return `its id "${view.id}" carries a version or a state`;
    if (!Array.isArray(view.needs)) return "it does not list what it needs";
    if (typeof view.render !== "function") return "it has no render";
    return null;
  };

  return {
    /** Registers a view under its slot. A view that does not conform is not registered, and the reason is logged. */
    register<D extends ViewData, P>(view: View<D, P>): boolean {
      const why = problem(view);
      if (why) {
        log(`views: ${String(view?.id)} is not registered: ${why}`);
        return false;
      }
      if (views.has(key(view.slot, view.id))) {
        log(`views: ${view.slot}/${view.id} is already registered; the first stays`);
        return false;
      }
      views.set(key(view.slot, view.id), view);
      return true;
    },

    /** The view for a slot: the configured one if it is registered under that slot, else the default. Undefined only if the default is not registered either. */
    resolve(slot: SlotId, config: RegistryConfig = {}): View<ViewData, unknown> | undefined {
      const wanted = config.views?.[slot];
      if (wanted !== undefined) {
        const view = views.get(key(slot, wanted));
        if (view) return view;
        log(`views: ${slot} is configured to "${wanted}", which is not registered for it; the default is used`);
      }
      const fallback = defaults[slot];
      return fallback === undefined ? undefined : views.get(key(slot, fallback));
    },

    /** Every registered view, for the conformance tests that run on all of them. */
    all(): View<ViewData, unknown>[] {
      return [...views.values()];
    },

    /** The slots whose default is not registered: a deployment with any is not complete. */
    missingDefaults(): SlotId[] {
      return SLOTS.filter((slot) => {
        const id = defaults[slot];
        return id === undefined || !views.has(key(slot, id));
      });
    },
  };
}

export type Registry = ReturnType<typeof createRegistry>;
