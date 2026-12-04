import { useCallback, useState } from "react";

/**
 * The theme of the frame (docs/design/spec-shell-control.md section 1): dark is the default and the demo theme; light is the second theme, chosen by a member (the account menu's switch)
 * and kept in the browser. The system's `prefers-color-scheme` is not read: a browser with no dark preference reports light, so reading it would make light the default for most
 * visitors and dark would never show. The spec also says the system preference switches the theme "until a member chooses"; that sentence is open with the Designer.
 */
export type ShellTheme = "light" | "dark";

const KEY = "pgdt.theme";

/** The theme to show: the member's choice if there is one, else dark. */
export function resolveTheme(stored: string | null | undefined): ShellTheme {
  return stored === "light" || stored === "dark" ? stored : "dark";
}

const read = (): string | null => {
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
};

/** The theme on screen and the way to choose one. The choice is kept; a blocked store only means it lasts until the page closes. */
export function useShellTheme(): [ShellTheme, (theme: ShellTheme) => void] {
  const [theme, setTheme] = useState<ShellTheme>(() => resolveTheme(read()));
  const choose = useCallback((next: ShellTheme) => {
    setTheme(next);
    try {
      window.localStorage.setItem(KEY, next);
    } catch {
      /* private window or blocked storage */
    }
  }, []);
  return [theme, choose];
}
