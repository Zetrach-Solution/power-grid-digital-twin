import type { Unit } from "@/data/types";

/** The two words the basis marker takes on a page, from the value the API serves (`basis`). Any other value has no chip, and then the nearby list is not built. */
export type BasisChip = "published flow" | "model estimate";
export function basisChip(basis: string | undefined): BasisChip | null {
  if (basis === "model estimate") return "model estimate";
  if (basis === "built on a published flow" || basis === "published flow") return "published flow";
  return null;
}

/**
 * The other substations of a substation's municipality, in the register's order and with no value: the net-flow details panel's context (Zetrach-Solution/power-grid-dt-history#1805, slice 3). The neighbourhood is the
 * municipality's code within the area, never its name, as for the nearby list below. Empty where the substation has no municipality code.
 */
export function sameMunicipality(units: Unit[], key: string): Unit[] {
  const me = units.find((u) => u.key === key);
  if (!me?.municipalityCode) return [];
  return units.filter((u) => u.key !== key && u.area === me.area && u.municipalityCode === me.municipalityCode);
}

export interface Nearby {
  /** The other substations of the municipality that show a value on the side in view, in register order. */
  rows: { index: number; unit: Unit; value: number; chip: BasisChip }[];
  /** How many other substations of the municipality show no value on that side. */
  noValue: number;
}

/**
 * The "other substations in the municipality" list of the station panel (the Validator's four conditions): the municipality (by its code, never its name) is the neighbourhood, the order is the register's and never
 * the value's, every row carries the basis chip, and the count of the others with no value on this side is given. It returns null, and the list is not drawn at all, if the focused
 * substation carries no municipality code or any row would have no chip: there is no partial version.
 */
export function nearby(units: Unit[], focusKey: string, values: ArrayLike<number> | undefined): Nearby | null {
  const me = units.find((u) => u.key === focusKey);
  // The neighbourhood is the municipality's identity (its code), not its name: Ikeda-cho and other names belong to two towns within one area. No code, no list.
  if (!me?.municipality || !me.municipalityCode || !values) return null;
  const rows: Nearby["rows"] = [];
  let noValue = 0;
  for (let i = 0; i < units.length; i++) {
    const u = units[i]!;
    if (u.key === focusKey || u.area !== me.area || u.municipalityCode !== me.municipalityCode) continue;
    const v = values[i]!;
    if (!Number.isFinite(v)) {
      noValue += 1;
      continue;
    }
    const chip = basisChip(u.basis);
    if (!chip) return null;
    rows.push({ index: i, unit: u, value: v, chip });
  }
  return { rows, noValue };
}
