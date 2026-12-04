import { Link, useLocation, type LinkProps } from "react-router-dom";

/** A router link that carries the current language (?lang=) to the next route, so the language survives navigation. An anchor (`#section`) stays at the end of the address. */
export function LangLink({ to, ...props }: LinkProps & { to: string }) {
  const { search } = useLocation();
  const lang = new URLSearchParams(search).get("lang");
  const at = to.indexOf("#");
  const path = at < 0 ? to : to.slice(0, at);
  const hash = at < 0 ? "" : to.slice(at);
  return <Link to={lang ? `${path}${path.includes("?") ? "&" : "?"}lang=${lang}${hash}` : to} {...props} />;
}
