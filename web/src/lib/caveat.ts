import type { TFunction } from "i18next";

/** The date a build was made, as the date alone: `{built}` in the member rows. */
export const builtDate = (builtAt: string) => builtAt.slice(0, 10);

/**
 * What stays visible on the card, and what sits behind the claim reference: the one-line lead row, and the full caveat, which names the build date ("an estimate under
 * development, built {built}"). Both are published rows, read the same for every audience; the internal caveat that named the run is held back, so the build's copy never
 * carries it (issue Zetrach-Solution/power-grid-dt-history#1535). The text is the product manager's row; this only fills its date from the build.
 */
export function cardCaveat(t: TFunction, builtAt: string): { visible: string; more: string } {
  return {
    visible: t("Headroom, caveat, member, lead", { built: builtDate(builtAt) }),
    more: t("Headroom, caveat, member", { built: builtDate(builtAt) }),
  };
}
