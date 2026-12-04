import { ChartLine, Gauge, TrendingDown, Zap, type LucideIcon } from "lucide-react";
import { useTranslation } from "react-i18next";
import { LangLink } from "@/components/LangLink";
import { useBuild } from "@/data/hooks";
import { useDocsTabs } from "@/pages/docsTabs";
import type { Lang } from "@/data/types";
import { builtDate } from "@/lib/caveat";
import { longDate } from "@/lib/time";
import { MODULES } from "@/modules";

/** One glyph per card, each different, for the task it leads to (decorative; the card's words are the label). */
const TASKS: { to: string; title: string; icon: LucideIcon }[] = [
  { to: "/map?layer=headroom", title: "Overview card, headroom", icon: Gauge },
  { to: "/map?layer=net", title: "Overview card, below zero", icon: TrendingDown },
  { to: "/map?layer=net", title: "Overview card, one substation", icon: Zap },
  { to: "/map?layer=net", title: "Overview card, compare series", icon: ChartLine },
];

/** The entries the navigation shows: a card for an entry that is not shown is left out, so the intro line stays true. */
const SHOWN = MODULES.filter((m) => m.hasContent).map((m) => m.path);

/** The first page: what the product can do, phrased as tasks, each pointing at the module where it lives. */
export default function Overview() {
  const { t, i18n } = useTranslation("workbench");
  const build = useBuild().data;
  const tabs = useDocsTabs();
  const ex = (k: string, ns: string) => i18n.exists(k, { ns });
  // Two groups, as the Designer called them: Data (the register; Download joins when its page has content) and About this site (the Documentation tabs that are drawn).
  const dataChips = [
    ...(SHOWN.includes("/data") && ex("Shell, navigation, register", "shell")
      ? [{ to: "/data/stations", label: t("Shell, navigation, register", { ns: "shell" }) }]
      : []),
  ];
  const aboutChips = [
    ...(tabs.about ? [{ to: "/docs/about", label: t("Shell, navigation, about", { ns: "shell" }) }] : []),
    ...(tabs.method ? [{ to: "/docs/method", label: t("Documentation, tab, method") }] : []),
    ...(tabs.sources ? [{ to: "/docs/sources", label: t("Documentation, tab, sources and terms") }] : []),
  ];
  const groups = [
    ...(dataChips.length > 0 && ex("Navigation, data", "workbench")
      ? [{ id: "data", heading: t("Navigation, data"), chips: dataChips }]
      : []),
    ...(aboutChips.length > 0 && ex("About, heading", "shell")
      ? [{ id: "about", heading: t("About, heading", { ns: "shell" }), chips: aboutChips }]
      : []),
  ];
  return (
    <div className="overflow-auto p-4 md:p-6" data-testid="overview">
      <h2 className="text-xl font-semibold">{t("Overview, heading")}</h2>
      <p className="mt-1 text-sm text-mute">{t("Overview, intro")}</p>
      {/* The orientation strip: what this is and how fresh it is. The "checked" date is per source group and the API does not serve it yet, so only the build date shows. */}
      <p className="mt-3 text-sm" data-testid="orientation">
        {t("Orientation, purpose")}
        {build && (
          <>
            {" "}
            {/* The dot, the label and the date stay on one line: at phone width the whole group wraps, never the date alone. */}
            <span className="whitespace-nowrap text-mute" data-testid="orientation-built">
              {"· "}
              {t("Orientation, built", { date: longDate(builtDate(build.builtAt), i18n.language as Lang) })}
            </span>
          </>
        )}
      </p>
      <ul className="mt-4 grid gap-3 sm:grid-cols-2">
        {/* No row, no card: a card whose words are not in the served copy is left out rather than shown as a key. */}
        {TASKS.filter((k) => SHOWN.includes(k.to.split("?")[0]!) && i18n.exists(k.title, { ns: "workbench" })).map(
          (k) => {
            const Icon = k.icon;
            return (
              <li key={k.title}>
                <LangLink
                  to={k.to}
                  className="flex h-full min-h-11 items-start gap-3 rounded-card border border-line bg-surface p-4 hover:border-ink"
                  data-testid="task-card"
                >
                  <Icon className="mt-0.5 h-5 w-5 shrink-0 text-mute" aria-hidden="true" />
                  <span className="block text-sm font-semibold">{t(k.title)}</span>
                </LangLink>
              </li>
            );
          },
        )}
      </ul>
      {/* The run from overview to functions to disclosure: under the cards, two groups of links, each a chip that opens the tab that holds it. No chip for a tab without content. */}
      {groups.length > 0 && (
        <div className="mt-5 space-y-3" data-testid="overview-groups">
          {groups.map((g) => (
            <section key={g.id} data-testid={`overview-group-${g.id}`}>
              <h3 className="text-sm font-semibold">{g.heading}</h3>
              <ul className="mt-1 flex flex-wrap gap-2">
                {g.chips.map((c) => (
                  <li key={c.to}>
                    <LangLink
                      to={c.to}
                      className="inline-flex min-h-11 items-center rounded-full border border-line bg-surface px-4 text-sm hover:border-ink"
                      data-testid="overview-chip"
                    >
                      {c.label}
                    </LangLink>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
