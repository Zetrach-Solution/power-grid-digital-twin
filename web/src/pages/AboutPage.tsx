import { useTranslation } from "react-i18next";

/**
 * The About tab: the member rows of the shell's About section (the PM's `shell.md`, member wording), in their order: what this is, sources, method, basemap and borders, how to use.
 * No row, no line. The pointers to other tabs are drawn only where that tab is: the Sources paragraph where the Sources and terms tab is, the Method paragraph where the Validation
 * tab is (it names both Method and Validation), so no sentence points at a page that is not there. The data console and glossary rows are not drawn: the console is the data team's.
 */
export function AboutPage({ sourcesTab, validationTab }: { sourcesTab: boolean; validationTab: boolean }) {
  const { t, i18n } = useTranslation("shell");
  const has = (k: string) => i18n.exists(k, { ns: "shell" });
  const block = (id: string, heading: string, rows: string[], drawn = true) => {
    const present = rows.filter(has);
    if (!drawn || !has(heading) || present.length === 0) return null;
    return (
      <section key={id} className="space-y-2" data-testid={`about-${id}`}>
        <h3 className="text-base font-semibold">{t(heading)}</h3>
        {present.map((k) => (
          <p key={k} className="text-sm leading-relaxed">
            {t(k)}
          </p>
        ))}
      </section>
    );
  };
  return (
    <article className="mx-auto w-full max-w-prose space-y-6 p-4 md:p-6" data-testid="about-page">
      {has("About, heading") && <h2 className="text-xl font-semibold">{t("About, heading")}</h2>}
      {block("what", "About, what this is, heading", ["About, what this is, text, member"])}
      {block("sources", "About, sources, heading", ["About, sources, intro"], sourcesTab)}
      {block("method", "About, method, heading", ["About, method, intro"], validationTab)}
      {block("basemap", "About, basemap and borders, heading", ["About, basemap and borders, text"])}
      {block("use", "About, how to use, heading", [
        "About, how to use, language",
        "About, how to use, open",
        "About, how to use, time",
        "About, how to use, register",
      ])}
    </article>
  );
}
