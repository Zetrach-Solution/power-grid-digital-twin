import { useTranslation } from "react-i18next";
import type { Lang, RegisterSource } from "@/data/types";

/** The cells' headings come from one served row, its five names joined by a dot (the PM's "Sources, columns"). */
const splitColumns = (row: string) => row.split(/\s*[·\u30fb]\s*/).filter(Boolean);

/**
 * The Sources and terms tab (docs/product/copy/register-sources.md): every source the register's values rest on, public or not, in the file's order, in the page's language. The rows
 * are the product manager's, placed as given: nothing is summarised, ranked or filled in here, and a source with no address shows its name and its own words, with no link. The
 * table's heading, column names and terms note are served rows; no row, no line.
 */
export function SourcesPage({ rows, lang }: { rows: RegisterSource[]; lang: Lang }) {
  const { t, i18n } = useTranslation("workbench");
  const has = (k: string, ns = "workbench") => i18n.exists(k, { ns });
  const columns = has("Sources, columns", "register")
    ? splitColumns(i18n.t("Sources, columns", { ns: "register" }))
    : [];
  const labelled = columns.length === 5;
  return (
    <div className="mx-auto w-full max-w-5xl space-y-3 overflow-auto p-4 md:p-6" data-testid="sources-page">
      {has("Documentation, sources and terms, heading") && (
        <h2 className="text-lg font-semibold">{t("Documentation, sources and terms, heading")}</h2>
      )}
      {has("Documentation, sources and terms, scope") && (
        <p className="text-sm text-mute" data-testid="sources-scope">
          {t("Documentation, sources and terms, scope")}
        </p>
      )}
      <div className="overflow-x-auto rounded-card border border-line max-md:hidden">
        <table className="w-full min-w-[56rem] border-collapse text-left text-sm" data-testid="sources-table">
          {labelled && (
            <thead className="bg-surface text-xs text-mute">
              <tr>
                {columns.map((c) => (
                  <th key={c} scope="col" className="px-3 py-2 font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {rows.map((r) => {
              const x = r[lang];
              return (
                <tr key={r.key} className="border-t border-line align-top" data-testid="sources-row">
                  <td className="px-3 py-2">
                    <SourceLinks x={x} />
                  </td>
                  <td className="px-3 py-2">{x.publisher}</td>
                  <td className="px-3 py-2">{x.provides}</td>
                  <td className="px-3 py-2">{x.terms}</td>
                  <td className="whitespace-nowrap px-3 py-2">{x.dateRead}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <ul className="space-y-2 md:hidden" data-testid="sources-cards">
        {rows.map((r) => {
          const x = r[lang];
          return (
            <li key={r.key} className="space-y-1 rounded-card border border-line p-3 text-sm" data-testid="sources-row">
              <div className="font-semibold">
                <SourceLinks x={x} />
              </div>
              <div className="text-xs text-mute">{x.publisher}</div>
              <div>{x.provides}</div>
              <div className="text-xs">{x.terms}</div>
              <div className="text-xs text-mute">
                {labelled ? `${columns[4]}: ` : ""}
                {x.dateRead}
              </div>
            </li>
          );
        })}
      </ul>
      {has("Sources, terms note", "register") && (
        <p className="text-xs text-mute" data-testid="sources-terms-note">
          {i18n.t("Sources, terms note", { ns: "register" })}
        </p>
      )}
      {/* The licence text of each open-source package in these pages (the build writes the file beside the page). A plain link in the same tab, drawn only where its row is served. */}
      {has("Documentation, sources and terms, notices link") && (
        <p className="text-xs" data-testid="sources-notices">
          <a
            href={`${import.meta.env.BASE_URL}THIRD_PARTY_NOTICES.txt`}
            className="inline-flex min-h-11 items-center text-accent-text underline md:min-h-0"
          >
            {t("Documentation, sources and terms, notices link")}
          </a>
        </p>
      )}
    </div>
  );
}

/** The Source cell: the source's name as a link to its page, and the other links after it; a source with no address is its name only. */
function SourceLinks({ x }: { x: RegisterSource["en"] }) {
  if (x.links.length === 0) return <span>{x.source}</span>;
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-2">
      {x.links.map((l, i) => (
        <span key={l.url} className="inline-flex items-baseline gap-x-2">
          {i > 0 && <span aria-hidden="true">·</span>}
          <a
            href={l.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center text-accent-text underline md:min-h-0"
          >
            {l.label}
          </a>
        </span>
      ))}
    </span>
  );
}
