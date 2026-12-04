import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/noto-sans-jp/400.css";
import "@fontsource/noto-sans-jp/700.css";
import "./styles/index.css";
import App from "./App";
import { SignInFailed } from "./auth/SignInFailed";
import { authSettings, callbackFailed, createSession, type AuthEnv } from "./auth/session";
import { langFromSearch } from "./i18n";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

// With an identity provider configured the page signs in first and renders only once it holds a token. The audience is whatever the API serves
// that token; nothing here chooses one.
async function main() {
  const settings = authSettings(import.meta.env as AuthEnv, window.location.origin);
  const root = createRoot(document.getElementById("root")!);
  if (settings) {
    const session = createSession(settings);
    const { pathname, search } = window.location;
    // A returning redirect that carries an error, or one that cannot be finished, ends on one sentence and a way to sign in again, never on a blank page.
    const failed = () =>
      root.render(
        <StrictMode>
          <SignInFailed lang={langFromSearch(search)} onRetry={() => void session.restart(search)} />
        </StrictMode>,
      );
    if (callbackFailed(pathname, search)) return failed();
    try {
      await session.start(pathname + search);
    } catch {
      if (pathname === "/oidc/callback") return failed();
      throw new Error("sign-in failed");
    }
  }
  root.render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
}
void main();
