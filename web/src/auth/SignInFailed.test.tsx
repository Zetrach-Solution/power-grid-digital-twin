import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SERVED_COPY } from "@/data/strings.served";
import { callbackFailed } from "./session";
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
