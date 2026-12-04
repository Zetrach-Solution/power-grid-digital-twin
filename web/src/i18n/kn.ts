/**
 * A published figure in a copy row is written {kn:path} and read from the key numbers by that path (docs/key_numbers.json shape).
 * It is never typed. A path that does not resolve to a number is left visible and loud, so a missing figure cannot pass for a real one.
 */
export function resolveKn(text: string, keyNumbers: unknown, locale: string): string {
  return text.replace(/\{kn:([^}]+)\}/g, (_, path: string) => {
    const value = path
      .split(".")
      .reduce<unknown>(
        (o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined),
        keyNumbers,
      );
    return typeof value === "number" ? new Intl.NumberFormat(locale).format(value) : `[missing key number: ${path}]`;
  });
}
