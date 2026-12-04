import { cn } from "@/lib/utils";

/** The inspector's controls (docs/design/spec-inspector-structure.md, the pill rule): a list row with a native checkbox, a segmented control, and a rectangular button. Nothing here is a pill. */
export const listRow = "flex min-h-7 cursor-pointer items-center gap-2 text-sm max-desk:min-h-11";
export const checkBox = "h-4 w-4 rounded-[3px] accent-accent max-desk:h-5 max-desk:w-5";

/** One segment of a joined segmented control: square-cornered at the ends by `radius-ctl`, the active one filled `surface-2` with a hairline inset and no accent fill. */
export const segment = (on: boolean) =>
  cn(
    "inline-flex min-h-7 flex-1 items-center justify-center border border-line px-2 text-sm first:rounded-l-ctl last:rounded-r-ctl [&:not(:first-child)]:-ml-px max-desk:min-h-11",
    on ? "bg-surface-2 text-ink shadow-[inset_0_0_0_1px_hsl(var(--line))]" : "bg-surface text-mute hover:text-ink",
  );

/** One tile of a segmented choice laid out two by two, for labels too long to share one row of a 280 px panel: the same fill as `segment`, a full outline and a rectangle of its own. */
export const tile = (on: boolean) =>
  cn(
    "inline-flex min-h-11 items-center justify-center rounded-ctl border border-line px-2 py-1 text-center [word-break:keep-all] text-sm desk:min-h-9",
    on ? "bg-surface-2 text-ink shadow-[inset_0_0_0_1px_hsl(var(--line))]" : "bg-surface text-mute hover:text-ink",
  );

/** A button is a rectangle at `radius-ctl`: the plain one, and the one primary action of a block. */
export const button = (primary = false) =>
  cn(
    "inline-flex min-h-7 w-full items-center justify-center rounded-ctl border px-3 text-sm max-desk:min-h-11",
    primary ? "border-ink bg-ink font-medium text-surface" : "border-line bg-surface text-ink hover:border-ink",
  );

/** A ghost button: no fill and no border at rest, ink text, the ink 6% overlay on hover; the inspector has no primary action at rest. */
export const ghostButton =
  "inline-flex min-h-7 w-full items-center justify-center gap-1.5 rounded-ctl px-3 text-sm text-ink hover:bg-ink/[0.06] focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50 max-desk:min-h-11";
