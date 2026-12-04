import { PUBLISHED_COPY } from "virtual:published-copy";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import { callbackFailed, signIn } from "./session";
import { SignInFailed } from "./SignInFailed";

describe("the callback that comes back with an error", () => {
  it("is told by its path and an error parameter, whatever the error is", () => {
    expect(callbackFailed("/oidc/callback", "?error=temporarily_unavailable&error_description=x")).toBe(true);
    expect(callbackFailed("/oidc/callback", "?error=access_denied")).toBe(true);
    expect(callbackFailed("/oidc/callback", "?code=abc&state=def")).toBe(false);
    expect(callbackFailed("/map", "?error=x")).toBe(false);
  });
  for (const lang of ["en", "ja"] as const)
    it(`draws the sentence and the sign-in-again button in the page's language: ${lang}`, () => {
      const html = renderToStaticMarkup(<SignInFailed lang={lang} onRetry={() => undefined} />);
      const rows = SERVED_COPY["account"]![lang]!;
      expect(html).toContain('data-testid="sign-in-again"');
      expect(html).toContain("top-mark");
      expect(html).toContain(rows["Not signed in, link"]!);
      expect(html).toContain(rows["Sign-in failed"]!);
      expect(html).not.toContain("error_description");
    });
});

describe("a sign-in that does not finish", () => {
  const failing = { start: () => Promise.reject(new Error("502 Bad Gateway")) };
  const holding = { start: () => Promise.resolve({ audience: null, email: null }) };

  it("says the identity provider did not answer when the start fails outside the callback", async () => {
    expect(await signIn(failing, "/", "")).toBe("unreachable");
    expect(await signIn(failing, "/map", "?lang=en")).toBe("unreachable");
  });
  it("says sign-in was refused when the callback carries an error or cannot be finished", async () => {
    expect(await signIn(holding, "/oidc/callback", "?error=access_denied")).toBe("refused");
    expect(await signIn(failing, "/oidc/callback", "?code=abc&state=def")).toBe("refused");
  });
  it("resolves null once a token is held", async () => {
    expect(await signIn(holding, "/", "")).toBeNull();
  });
  for (const lang of ["en", "ja"] as const)
    it(`draws the no-answer sentence, not the refusal, and the sign-in-again button: ${lang}`, () => {
      const html = renderToStaticMarkup(<SignInFailed lang={lang} reason="unreachable" onRetry={() => undefined} />);
      const rows = PUBLISHED_COPY["account"]![lang]!;
      expect(rows["Sign-in unreachable"]).toBeTruthy();
      expect(html).toContain(rows["Sign-in unreachable"]!);
      expect(html).not.toContain(rows["Sign-in failed"]!);
      expect(html).toContain(rows["Not signed in, link"]!);
      expect(html).toContain('role="alert"');
    });
});
