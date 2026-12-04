/** The layer in view, from the address and the series: headroom where the address says so; otherwise PV or total demand where that is the one series drawn, and net flow in every other case. */
export function layerOf(params: URLSearchParams, series: readonly string[]): "net" | "pv" | "demand" | "headroom" {
  if (params.get("layer") === "headroom") return "headroom";
  return series.length === 1 && (series[0] === "pv" || series[0] === "demand") ? series[0] : "net";
}
