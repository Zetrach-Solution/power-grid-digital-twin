import type { Unit } from "@/data/types";

/** The register's count of substations in a scope: the served units of the chosen areas (all of them when none is chosen), counted here and never typed. */
export function registerCount(units: Pick<Unit, "area">[], areas: string[]): number {
  return areas.length === 0 ? units.length : units.filter((u) => areas.includes(u.area)).length;
}
