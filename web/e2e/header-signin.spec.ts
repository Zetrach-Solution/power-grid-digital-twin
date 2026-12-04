import { expect, test, type Page } from "./base";

// The header's signed-in line and sign-out control, for both audiences in both languages. The page's session is the module `@/auth/session`; this puts a
// signed-in account into it the way a finished login does (the dev server serves the same module instance the page uses), with a sign-out that counts its calls.
// The real end-session path (the identity provider's sign-out redirect) is covered in src/auth/session.test.ts.
async function signIn(page: Page, account: string | null) {
  await page.evaluate(async (a) => {
    const path = "/src/auth/session.ts";
    const m = await import(/* @vite-ignore */ path);
    (window as unknown as { __signOuts: number }).__signOuts = 0;
    m.setSignedIn({
      account: a,
      signOut: async () => {
        (window as unknown as { __signOuts: number }).__signOuts += 1;
      },
    });
  }, account);
}

for (const audience of ["member", "internal"] as const)
  for (const [lang, line, out] of [
    ["en", "Signed in as Test User", "Sign out"],
    ["ja", "Test Userでログイン中", "ログアウト"], // cjk-ok: ja-ui
  ] as const)
    test(`the header shows who is signed in and a sign-out control: ${audience}, ${lang}`, async ({ page }) => {
      await page.goto(`/map?lang=${lang}${audience === "internal" ? "&audience=internal" : ""}`);
      await expect(page.getByTestId("map-region")).toBeVisible();
      await expect(page.getByTestId("signed-in")).toHaveCount(0); // fixtures: nobody is signed in
      await signIn(page, "Test User");
      await expect(page.getByTestId("signed-in")).toBeVisible();
      // The line is visible at every width: inline in the bar on a wide screen, on its own row under the title on a phone.
      await expect(page.getByText(line).locator("visible=true")).toHaveCount(1);
      await expect(page.getByTestId("sign-out")).toHaveText(out);
      await page.getByTestId("sign-out").click();
      expect(await page.evaluate(() => (window as unknown as { __signOuts: number }).__signOuts)).toBe(1);
      // The header never names the audience or the account's role: the line is the account and nothing else.
      await expect(page.getByTestId("frame-top-bar")).not.toContainText(/internal|partner|authenticated|member/i);
    });

test("an account with no name shows its email in the line; with neither, only the sign-out control", async ({
  page,
}) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await signIn(page, "person@example.org");
  await expect(page.getByTestId("signed-in")).toContainText("Signed in as person@example.org");
  await signIn(page, null);
  await expect(page.getByTestId("signed-in")).not.toContainText("Signed in as");
  await expect(page.getByTestId("sign-out")).toBeVisible();
});

test("an account whose own name contains an audience word is shown verbatim", async ({ page }) => {
  await page.goto("/map?lang=en");
  await expect(page.getByTestId("map-region")).toBeVisible();
  await signIn(page, "Member Services");
  await expect(page.getByTestId("signed-in")).toContainText("Signed in as Member Services");
});
