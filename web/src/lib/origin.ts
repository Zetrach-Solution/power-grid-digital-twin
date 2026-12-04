/**
 * An address the build names as a path ("/api", "/auth/realms/pgdt", "/basemap/japan.pmtiles") is resolved against the page's own origin when the page runs, so one build serves
 * every host it is put behind. An absolute address (a development build pointed at the loopback, a test) is returned as it is. Libraries that compare or prefix an address
 * (the identity provider's issuer check, the `pmtiles://` protocol) need the absolute form.
 */
export const atOrigin = (address: string, origin: string = window.location.origin): string =>
  new URL(address, origin).href;

/** The same for an optional build setting: nothing stays nothing, and outside a browser (a unit test) the address is left as written. */
export const resolved = (address: string | null | undefined): string | undefined =>
  address ? (typeof window === "undefined" ? address : atOrigin(address)) : undefined;
