/**
 * The smallest finite value of a series and the hour it falls in. An hour with no value (NaN, or any value that is not finite) is not an hour of the series and is never the minimum.
 * When several hours share the minimum the earliest one is returned: the first of them in the year, so the answer does not depend on how the series is stored or scanned.
 * Null where no hour has a value. The value is signed: a net flow below zero is a negative number.
 */
export function lowestFinite(values: ArrayLike<number>): { value: number; hour: number } | null {
  let at = -1;
  for (let h = 0; h < values.length; h++) {
    const v = values[h]!;
    // Strictly smaller: a tie keeps the earlier hour.
    if (Number.isFinite(v) && (at < 0 || v < values[at]!)) at = h;
  }
  return at < 0 ? null : { value: values[at]!, hour: at };
}

/**
 * A number as text with the typographic minus sign (U+2212) where it is negative, in place of the keyboard hyphen the number formatter writes. A value that rounds to zero in the text
 * ("-0.0", from -0.04 at one decimal) is written without a sign: a minus appears only where the displayed number is below zero.
 */
export const trueMinus = (text: string): string => {
  // The sign is the keyboard hyphen or, where a locale's formatter writes it, the true minus already.
  const sign = text.startsWith("-") || text.startsWith("−");
  if (!sign) return text;
  const rest = text.slice(1);
  // A value that rounds to zero in the text has no sign.
  return /^0([.,]0+)?$/.test(rest) ? rest : "−" + rest;
};
