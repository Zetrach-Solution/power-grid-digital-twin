/**
 * The CSV as a file's contents. It starts with one byte order mark so a spreadsheet reads the Japanese names as UTF-8: the data side serves the file with one,
 * but a response read as text drops it, so it is put back here.
 */
export function csvBlob(text: string): Blob {
  const bom = String.fromCharCode(0xfeff);
  return new Blob([text.startsWith(bom) ? text : bom + text], { type: "text/csv;charset=utf-8" });
}

/** A file the data side made, saved as it is under the name it gave. A CSV keeps its byte order mark (see `csvBlob`); anything else is saved as text of its own type. */
export function downloadFile(name: string, text: string, type: string) {
  const blob = type.startsWith("text/csv") ? csvBlob(text) : new Blob([text], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** A file the data side made, saved byte for byte under the name it gave (a Parquet file, a ZIP, or a CSV that already carries its byte order mark). */
export function downloadBlob(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  // The click starts the save from the URL; it is released once the browser has taken it.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function downloadCsv(name: string, text: string) {
  const url = URL.createObjectURL(csvBlob(text));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
