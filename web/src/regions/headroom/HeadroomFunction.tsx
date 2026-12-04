import { Fragment, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { SeriesDownload } from "@/components/SeriesDownload";
import { useBundle, useHeadroomMap, useReachedShare } from "@/data/hooks";
import { gridData } from "@/data";
import { ApiError } from "@/data/api";
import type { Lang } from "@/data/types";
import { downloadCsv } from "@/lib/export";
import { button, ghostButton, tile } from "@/lib/controlStyles";
import { cn } from "@/lib/utils";
import { AreaList } from "@/regions/AreaList";
import { DIRECTION_OF, TECHNOLOGIES, useGrid, type Technology } from "@/state/store";
import { useDirection } from "@/state/useDirection";

import { useTechnology } from "@/state/useTechnology";

const TECH_ROW: Record<Technology, string> = {
  "data-centre": "Technology, data centre",
  "battery-charging": "Technology, battery charging",
  "battery-discharging": "Technology, battery discharging",
  pv: "Technology, PV",
};

/**
 * The function region of the headroom module: the direction (only where the audience is served more than one), the area filter, and the export
 * of the focused station. There is no list of stations and no sort.
 */
/** A label's parenthesised word stays whole: a line may break before the opening parenthesis (the text is unchanged, so a reader and a test read the same words). */
const breakBeforeParen = (label: string): ReactNode =>
  label.split(/(?=[(（])/).map((part, i) =>
    i === 0 ? (
      part
    ) : (
      <Fragment key={i}>
        <wbr />
        {part}
      </Fragment>
    ),
  );

export function HeadroomFunctionRegion() {
  const { t, i18n } = useTranslation("headroom");
  const lang = i18n.language as Lang;
  const share = useReachedShare();
  const bundle = useBundle();
  const direction = useDirection();
  const { areas, showLongFeeder, setTechnology, setShowLongFeeder } = useGrid();
  const technology = useTechnology();
  // What the click of the map's file came to: the file is saved, or the page says that none was made (a refusal and a failure each have a row; with no row the line stays blank).
  const [fileState, setFileState] = useState<"idle" | "refused" | "failed">("idle");
  const saveFile = async () => {
    setFileState("idle");
    try {
      // The file is the data side's: every substation that shows a value on this map, each row with its basis and caveat. The page saves it as it is.
      downloadCsv(`headroom-${direction}.csv`, await gridData.getHeadroomExport(direction, lang));
    } catch (e) {
      // The route refuses a caller it may not serve (403, or 503 until it is switched on): no retry will change that. Anything else is a failure that offers one.
      setFileState(e instanceof ApiError && (e.status === 403 || e.status === 503) ? "refused" : "failed");
    }
  };
  const map = useHeadroomMap(direction);
  const kinds = bundle.data?.headroomKinds ?? [];

  return (
    <div className="flex flex-col gap-4 p-3" data-testid="function-region">
      <section>
        <h2 className="mb-1 text-xs font-medium">{t("Technology, heading")}</h2>
        <div className="grid grid-cols-2 gap-1" role="radiogroup" aria-label={t("Technology, heading")}>
          {TECHNOLOGIES.filter((x) => kinds.includes(DIRECTION_OF[x])).map((x) => (
            <button
              key={x}
              role="radio"
              aria-checked={technology === x}
              className={tile(technology === x)}
              onClick={() => setTechnology(x)}
              data-testid={`tech-${x}`}
            >
              {breakBeforeParen(t(TECH_ROW[x]))}
            </button>
          ))}
        </div>
        <p className="mt-1.5 text-xs text-mute" data-testid="direction-echo" data-direction={direction}>
          {t("Headroom, side, heading")}:{" "}
          {t(direction === "load" ? "Headroom, side, load" : "Headroom, side, reverse flow")}
        </p>
      </section>
      <section data-testid="map-shows">
        <h2 className="mb-1 text-xs font-medium">{t("Map shows, heading", { ns: "workbench-controls" })}</h2>
        <p className="text-xs">
          {share === undefined ? "" : t("Map shows, headroom", { ns: "workbench-controls", share })}
        </p>
      </section>
      {map.data?.longFeederLikely && (
        <section>
          <h2 className="mb-1 text-xs font-medium">{t("Layers, heading", { ns: "workbench-controls" })}</h2>
          <button
            className={cn(button(), showLongFeeder && "border-ink")}
            aria-pressed={showLongFeeder}
            onClick={() => setShowLongFeeder(!showLongFeeder)}
            data-testid="toggle-long-feeder"
          >
            {t("Long-feeder flag, toggle", { ns: "workbench-controls" })}
          </button>
        </section>
      )}
      <section>
        <h2 className="mb-1 text-xs font-medium">{t("Areas, heading", { ns: "workbench-controls" })}</h2>
        <AreaList />
      </section>
      {areas.length === 1 && (
        <section>
          <SeriesDownload key={areas[0]} scope={{ scope: "area", area: areas[0]! }} />
        </section>
      )}
      <section>
        <button className={ghostButton} onClick={() => void saveFile()} data-testid="export">
          {t("Download, button, map", { ns: "workbench-controls" })}
        </button>
        <div role="status" aria-live="polite" className="mt-1 text-xs" data-testid="export-state">
          {fileState !== "idle" && i18n.exists("Series download, failed", { ns: "workbench-controls" })
            ? t("Series download, failed", { ns: "workbench-controls" })
            : null}
          {fileState === "failed" && i18n.exists("Series download, retry", { ns: "workbench-controls" }) && (
            <button
              className="ml-2 inline-flex min-h-11 items-center px-2 text-accent underline"
              onClick={() => void saveFile()}
              data-testid="export-retry"
            >
              {t("Series download, retry", { ns: "workbench-controls" })}
            </button>
          )}
        </div>
      </section>
    </div>
  );
}
