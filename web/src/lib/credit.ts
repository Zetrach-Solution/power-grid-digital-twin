const escape = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/**
 * The map's credit as the basemap control draws it: the served row's text with its one kind of markup, a link `[text](https://...)`, turned into an anchor that opens in a new
 * tab. Everything else is escaped text. A link whose address is not https is left as plain text.
 */
export function creditHtml(row: string): string {
  let out = "";
  let at = 0;
  for (const m of row.matchAll(/\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g)) {
    out += escape(row.slice(at, m.index));
    out += `<a href="${escape(m[2]!)}" target="_blank" rel="noopener noreferrer">${escape(m[1]!)}</a>`;
    at = m.index! + m[0].length;
  }
  return out + escape(row.slice(at));
}
