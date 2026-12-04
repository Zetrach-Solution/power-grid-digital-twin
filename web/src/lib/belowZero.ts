/**
 * The count of substations below zero behind a served share: the served share (four decimals) times the served count of counted substations, rounded. It is never computed from the displayed
 * percent, which has lost two decimals and would be off by tens of substations at the largest set. The served share has four decimals, so the rounding recovers the exact count for any set of up to 9,999 substations.
 */
export const belowZeroCount = (share: number, m: number) => Math.round(share * m);
