import { createFixtureData } from "../src/data/fixture";
import { SERVED_COPY } from "../src/data/strings.served";
import { expect, test, type Page } from "./base";
import { open } from "./helpers";
import { captureMap, MAX_INK_SHARE, measure } from "./ink";
// The national threshold: RING_FROM_ZOOM in src/lib/markDraw.ts (NATIONAL_BELOW_ZOOM), read here as its value because that module reads the build's environment, which Node does not have.
const RING_FROM_ZOOM = 6;

// The screen (docs/design/spec-screening.md, Zetrach-Solution/power-grid-dt-history#1508): the member types a condition, the map marks who meets it, and the tag counts them on the decided stations. The counts here are
// recomputed from the synthetic fixture's served values, never typed.
const data = createFixtureData("member");
const W = SERVED_COPY["workbench"]!.en;
const FORBIDDEN =
  /\b(unusual|anomal\w*|outliers?|alerts?|violating|overloaded|at risk|critical|peaks?|rank\w*|top \d|highest|sort\w*|ordered)\b/i;

const countAt = async (hour: number, test: (v: number) => boolean, variable: "net" | "pv" | "demand" = "net") => {
  const f = await data.getFrame(hour, variable);
  const values = [...f.values].filter(Number.isFinite);
  return { n: values.filter(test).length, w: values.length };
};
const hourOf = async (page: Page) => Number(await page.getByTestId("map-region").getAttribute("data-hour"));

test("the popover offers its quantities and the five operators, with no value, and screens nothing until one is typed", async ({
  page,
}, info) => {
  test.skip(info.project.name === "phone", "the phone's sheet has its own test");
  await open(page, "/map?lang=en");
  await page.getByTestId("screen-button").click();
  await expect(page.getByTestId("screen-panel")).toBeVisible();
  // The dialog is named once, by its heading: no second label with the same words.
  await expect(page.getByRole("dialog", { name: W["Screen, title"] })).toHaveCount(1);
  await expect(page.getByTestId("screen-panel")).not.toHaveAttribute("aria-label", /.*/);
  const options = (id: string) =>
    page
      .getByTestId(id)
      .locator("option")
      .evaluateAll((os) => os.map((o) => o.textContent));
  expect(await options("screen-quantity-0")).toEqual(
    ["net flow", "PV", "total demand", "headroom"].map((q) => W[`Scope bar, cell, ${q}`]),
  );
  expect(await options("screen-operator-0")).toEqual(
    ["above", "below", "between", "at least", "at most"].map((o) => W[`Screen, operator, ${o}`]),
  );
  await expect(page.getByTestId("screen-value-0")).toHaveValue("");
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  await expect(page.getByTestId("legend-screen-not-decided")).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("screen")).toMatch(/^all!net~gt~~$/);
});

test("a net-flow condition at the hour counts n of w from the served frame, names the hour, and says the values are not validated", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  await open(page, "/map?lang=en");
  await page.getByTestId("screen-button").click();
  await page.getByTestId("screen-value-0").fill("0");
  await page.getByTestId("screen-panel-close").click();
  const hour = await hourOf(page);
  const { n, w } = await countAt(hour, (v) => v > 0);
  const tag = page.getByTestId("screen-tag");
  await expect(tag).toHaveText(`${n} of ${w} substations with a value are within the screen`);
  const condition = page.getByTestId("screen-condition");
  await expect(condition).toContainText("Estimated net flow, at ");
  await expect(condition).toContainText(", above 0 MW. Hourly values are not validated.");
  await expect(page.getByTestId("legend-screen-not-decided").first()).toBeAttached();
  // A link reopens the same screen.
  expect(new URL(page.url()).searchParams.get("screen")).toBe("all!net~gt~0~");
  await page.reload();
  await expect(page.getByTestId("screen-tag")).toHaveText(
    `${n} of ${w} substations with a value are within the screen`,
  );
  // The strip carries no forbidden word.
  expect(await page.getByTestId("screen-strip").innerText()).not.toMatch(FORBIDDEN);
  // The tag's close is a 28 px mark on a wide screen.
  const close = (await page.getByTestId("screen-tag-close").boundingBox())!;
  expect([close.width, close.height]).toEqual([28, 28]);
  // The tag's close removes the screen.
  await page.getByTestId("screen-tag-close").click();
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("screen")).toBeNull();
});

test("at the selected hour, the count and the hour in the condition move with the time; between takes two values", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  const tags: string[] = [];
  for (const t of [100, 4000]) {
    await open(page, `/map?lang=en&t=${t}&screen=all!net~bt~-1~1`);
    expect(await hourOf(page)).toBe(t);
    const { n, w } = await countAt(t, (v) => v >= -1 && v <= 1);
    await expect(page.getByTestId("screen-tag")).toHaveText(
      `${n} of ${w} substations with a value are within the screen`,
    );
    // A negative number is printed with the minus sign, not the hyphen it was typed with.
    await expect(page.getByTestId("screen-condition")).toContainText(", between −1 and 1 MW");
    tags.push(await page.getByTestId("screen-condition").innerText());
  }
  expect(tags[0]).not.toBe(tags[1]);
});

test("the condition line groups a typed number as the tag groups its counts, keeps its decimals, and prints a negative with the minus sign", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the words");
  for (const [lang, low, high] of [
    ["en", "−99,999.25", "12,345"],
    ["ja", "−99,999.25", "12,345"],
  ] as const) {
    await open(page, `/map?lang=${lang}&t=4000&screen=all!net~bt~-99999.25~12345`);
    const line = await page.getByTestId("screen-condition").innerText();
    expect(line, lang).toContain(low);
    expect(line, lang).toContain(high);
    expect(line, lang).not.toMatch(/-\d/);
  }
});

test("PV and total demand at the hour count n of w from that hour's served frame of each, and the condition names them", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  for (const [code, row, test] of [
    ["pv", "PV", (v: number) => v > 1],
    ["demand", "total demand", (v: number) => v <= 2],
  ] as const) {
    const value = code === "pv" ? "1" : "2";
    const op = code === "pv" ? "gt" : "le";
    await open(page, `/map?lang=en&t=4000&screen=all!${code}~${op}~${value}~`);
    const { n, w } = await countAt(4000, test, code);
    // The fixture's frames differ by variable, so a count that read the net-flow frame would not agree.
    expect((await countAt(4000, test)).n, code).not.toBe(n);
    await expect(page.getByTestId("screen-tag")).toHaveText(
      `${n} of ${w} substations with a value are within the screen`,
    );
    const named = SERVED_COPY["workbench-controls"]!.en[`Variable, ${row}, in text`]!;
    await expect(page.getByTestId("screen-condition")).toContainText(`Estimated ${named}, at `);
    await expect(page.getByTestId("screen-condition")).toContainText(`${value} MW. Hourly values are not validated.`);
  }
});

for (const lang of ["en", "ja"] as const)
  test(`the condition line names net flow, PV and total demand by the copy's in-text rows: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "one width for the words");
    // The line's opening, from the PM's "Screen, condition" row up to its statistic, with {quantity} filled from "Variable, <series>, in text": the copy owns the casing, not code.
    const row = SERVED_COPY["workbench"]![lang]["Screen, condition"]!;
    for (const [code, series] of [
      ["net", "net flow"],
      ["pv", "PV"],
      ["demand", "total demand"],
    ] as const) {
      await open(page, `/map?lang=${lang}&t=4000&screen=all!${code}~gt~1~`);
      const named = SERVED_COPY["workbench-controls"]![lang][`Variable, ${series}, in text`]!;
      const opening = row.slice(0, row.indexOf("{statistic}")).replace("{quantity}", named);
      expect(await page.getByTestId("screen-condition").innerText(), code).toMatch(
        new RegExp(`^${opening.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`),
      );
    }
  });

test("a year statistic counts n of w on the served station statistics, w is the stations with a stored series, and it holds still as the time bar moves", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  const units = (await data.getBundle()).units;
  for (const [code, stat, arg, op, value, test, statistic, unit] of [
    ["net", "max", undefined, "gt", "10", (v: number) => v > 10, W["Screen, statistic, largest"]!, "MW"],
    ["net", "min", undefined, "lt", "-1.5", (v: number) => v < -1.5, W["Screen, statistic, smallest"]!, "MW"],
    ["demand", "percentile", 90, "ge", "10", (v: number) => v >= 10, "percentile 90 of its own hours", "MW"],
    ["net", "hours_above", 5, "ge", "5000", (v: number) => v >= 5000, "hours above 5 MW in FY2024", "hours"],
  ] as const) {
    const code2 = { max: "max", min: "min", percentile: "pct", hours_above: "hrs" }[stat];
    await open(page, `/map?lang=en&t=100&screen=all!${code}~${op}~${value}~~${code2}~${arg ?? ""}`);
    const served = [...(await data.getStationStatistics(code, stat, arg))];
    const n = served.filter((v) => Number.isFinite(v) && test(v)).length;
    // {w} is the values received, never the register count: the stations with no stored series are null.
    const w = units.filter((u) => u.hasSeries).length;
    expect(served.filter(Number.isFinite).length, stat).toBe(w);
    expect(w, stat).toBeLessThan(units.length);
    // A threshold inside the served values, so a count that read another statistic would not agree.
    expect(n, stat).toBeGreaterThan(0);
    expect(n, stat).toBeLessThan(w);
    const tag = page.getByTestId("screen-tag");
    await expect(tag).toHaveText(`${n} of ${w} substations with a value are within the screen`);
    await expect(page.getByTestId("legend-screen-not-decided").first()).toContainText(
      `${units.length - w} of ${units.length}`,
    );
    const condition = page.getByTestId("screen-condition");
    await expect(condition).toContainText(`, ${statistic}, `);
    // The member's number as the line prints it: grouped, with the minus sign.
    const printed = Number(value).toLocaleString("en-GB", { maximumFractionDigits: 20 }).replace("-", "−");
    await expect(condition).toContainText(`${printed} ${unit}. Hourly values are not validated.`);
    // A year statistic never names an hour: no clock time in the line.
    await expect(condition).not.toHaveText(/\d{1,2}:\d{2}/);
    // The time bar moves; the count and the words do not.
    const before = await page.getByTestId("screen-strip").innerText();
    await page.getByTestId("cursor-slider").focus();
    await page.keyboard.press("PageUp");
    await expect.poll(() => hourOf(page)).toBe(124);
    await expect(tag).toHaveText(`${n} of ${w} substations with a value are within the screen`);
    expect(await page.getByTestId("screen-strip").innerText()).toBe(before);
  }
});

test("the statistic is a choice for net flow, PV and total demand, and a percentile screens nothing until its p is typed", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the rows");
  await open(page, "/map?lang=en");
  await page.getByTestId("screen-button").click();
  expect(
    await page
      .getByTestId("screen-statistic-0")
      .locator("option")
      .evaluateAll((os) => os.map((o) => o.textContent)),
  ).toEqual(["hour", "largest", "smallest", "percentile", "hours above"].map((s) => W[`Screen, statistic, ${s}`]));
  await page.getByTestId("screen-statistic-0").selectOption("percentile");
  await expect(page.getByTestId("screen-arg-0")).toBeVisible();
  await page.getByTestId("screen-value-0").fill("5");
  // No p: nothing is screened.
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  // p out of range is refused in the field, as the API would refuse it.
  await page.getByTestId("screen-arg-0").fill("100");
  await expect(page.getByTestId("screen-arg-0")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  await page.getByTestId("screen-arg-0").fill("50");
  await page.getByTestId("screen-panel-close").click();
  await expect(page.getByTestId("screen-tag")).toBeVisible();
  expect(new URL(page.url()).searchParams.get("screen")).toBe("all!net~gt~5~~pct~50");
  // Another statistic clears the number: hours above a value asks for its own.
  await page.getByTestId("screen-button").click();
  await page.getByTestId("screen-statistic-0").selectOption("hours above");
  await expect(page.getByTestId("screen-arg-0")).toHaveValue("");
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  // Headroom offers no statistic but its own.
  await page.getByTestId("screen-quantity-0").selectOption("headroom");
  await expect(page.getByTestId("screen-statistic-0").locator("option")).toHaveCount(0);
  await expect(page.getByTestId("screen-arg-0")).toHaveCount(0);
});

test("a headroom condition counts on the served screening value of the side in view and carries the card's caveat with its link", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  await page.goto("/map?layer=headroom&lang=en&screen=all!headroom~ge~1~");
  await expect(page.getByTestId("map-region")).toBeVisible();
  const map = (await data.getHeadroomMap("reverse"))!;
  const values = [...map.values].filter(Number.isFinite);
  const n = values.filter((v) => v >= 1).length;
  await expect(page.getByTestId("screen-tag")).toHaveText(
    `${n} of ${values.length} substations with a value are within the screen`,
  );
  const condition = page.getByTestId("screen-condition");
  // The statistic's condition-only row: the line says MW once, so "(MW)" is not in it.
  await expect(condition).toContainText("Indicative headroom, reached or exceeded in at least");
  await expect(condition).toContainText("at least 1 MW. Hourly values are not validated.");
  await expect(condition).not.toContainText("(MW)");
  // The side is mid-line, so it is the screen's own lower-case row, not the card's.
  await expect(condition).toContainText(`, ${W["Screen, side, reverse flow, in condition"]}, at least 1 MW`);
  const caveat = page.getByTestId("screen-headroom-caveat");
  await expect(caveat).toContainText(SERVED_COPY["headroom"]!.en["Claim reference"]!);
  await expect(caveat.getByRole("link")).toHaveAttribute("href", /\/docs\/method\?lang=en/);
  // The no-value stations are counted in the key, never in the tag.
  await expect(page.getByTestId("legend-screen-not-decided").first()).toBeAttached();
  expect(await page.getByTestId("screen-strip").innerText()).not.toMatch(FORBIDDEN);
  // In Japanese too the line carries the condition-only form, so the unit is not doubled inside the outer parentheses.
  await page.goto("/map?layer=headroom&lang=ja&screen=all!headroom~ge~1~");
  const ja = SERVED_COPY["workbench"]!.ja["Screen, statistic, headroom, in condition"]!;
  const [before, after] = ja.split("{share}") as [string, string];
  await expect(condition).toContainText(new RegExp(`${before}\\d+${after}`));
  await expect(condition).not.toContainText("(MW)");
  await expect(condition).toContainText(SERVED_COPY["workbench"]!.ja["Screen, side, reverse flow, in condition"]!);
});

test("under Any condition a station meeting one condition on a value is decided, and the tag counts the decided stations", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the counts");
  await open(page, "/map?lang=en&t=200&screen=any!net~gt~0~!headroom~ge~1~");
  const frame = await data.getFrame(200);
  const head = (await data.getHeadroomMap("reverse"))!.values;
  let n = 0;
  let w = 0;
  for (let i = 0; i < frame.values.length; i++) {
    const a = frame.values[i]!;
    const b = head[i]!;
    const met = (Number.isFinite(a) && a > 0 ? 1 : 0) + (Number.isFinite(b) && b >= 1 ? 1 : 0);
    const decided = met > 0 || (Number.isFinite(a) && Number.isFinite(b));
    if (decided) w++;
    if (met > 0) n++;
  }
  await expect(page.getByTestId("screen-tag")).toHaveText(
    `${n} of ${w} substations with a value are within the screen`,
  );
  // A later condition is the {next} of the joined row, in its ", next" row: mid-sentence, so lower case in English.
  const next = W["Screen, condition, headroom, next"]!;
  await expect(page.getByTestId("screen-condition")).toContainText(
    `; or ${next.slice(0, next.indexOf("{statistic}"))}`,
  );
  await expect(page.getByTestId("screen-condition")).not.toContainText("; or Indicative");
});

for (const lang of ["en", "ja"] as const)
  test(`a later condition reads its ", next" row, and the first keeps its own: ${lang}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "one width for the words");
    const rows = SERVED_COPY["workbench"]![lang];
    const named = (series: string) => SERVED_COPY["workbench-controls"]![lang][`Variable, ${series}, in text`]!;
    const opening = (row: string, series: string) =>
      row.slice(0, row.indexOf("{statistic}")).replace("{quantity}", named(series));
    const joined = rows["Screen, condition, joined, all"]!;
    const join = joined.slice(joined.indexOf("{first}") + "{first}".length, joined.indexOf("{next}"));
    await open(page, `/map?lang=${lang}&t=4000&screen=all!net~gt~0~!demand~ge~1~`);
    const line = await page.getByTestId("screen-condition").innerText();
    expect(line.startsWith(opening(rows["Screen, condition"]!, "net flow")), line).toBe(true);
    expect(line).toContain(`${join}${opening(rows["Screen, condition, next"]!, "total demand")}`);
  });

// A condition with no value at any station, whatever the cause, says so in place of a count: never "0 of 0". The map is left as it is with no screen, so the key has no screen row.
for (const [played, screen, cause] of [
  ["refused", "all!net~gt~10~~max~", "the station statistics route refuses"],
  ["none", "all!demand~ge~10~~pct~90", "the route answers with no value"],
  ["no-frame", "all!pv~gt~1~", "the run serves no PV frame"],
  ["no-frame", "any!net~gt~0~!demand~le~2~", "the run serves no total-demand frame, under Any condition"],
] as const)
  test(`with no values the tag says so in place of a count: ${cause}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "one width for the words");
    await open(page, `/map?lang=en&t=4000&screen=${screen}&screenValues=${played}`);
    await expect(page.getByTestId("screen-tag")).toHaveText(W["Screen, tag, no values"]!);
    await expect(page.getByTestId("screen-strip")).not.toContainText(/\d+ of \d+/);
    // The condition is still stated, with its caveat, so the member sees what found no values.
    await expect(page.getByTestId("screen-condition")).toContainText("Hourly values are not validated.");
    await expect(page.getByTestId("legend-screen-not-decided")).toHaveCount(0);
    if (played === "no-frame") {
      await open(page, `/map?lang=ja&t=4000&screen=${screen}&screenValues=${played}`);
      await expect(page.getByTestId("screen-tag")).toHaveText(SERVED_COPY["workbench"]!.ja["Screen, tag, no values"]!);
    }
  });

test("on a phone the conditions are a sheet with 44 px targets, and the tag wraps rather than being cut", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "phone", "the phone's sheet");
  await open(page, "/map?lang=ja&screen=all!net~gt~0~");
  // With a screen set, the tag's row opens the conditions.
  await page.getByTestId("screen-tag-open").first().click();
  const panel = page.getByTestId("screen-panel").first();
  await expect(panel).toHaveAttribute("data-sheet", "true");
  for (const id of ["screen-quantity-0", "screen-operator-0", "screen-value-0", "screen-panel-close"]) {
    const box = (await panel.getByTestId(id).boundingBox())!;
    expect(box.height, id).toBeGreaterThanOrEqual(44);
  }
  await page.getByTestId("screen-panel-close").first().click();
  const tag = page.getByTestId("screen-tag").first();
  await expect(tag).toBeVisible();
  expect(await tag.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
});

// Acceptance 3 and the rule of docs/design/spec-screening.md: at national zoom the screen draws no ring and shows only as the fade of the stations not within it, and the ink it adds is at
// most 10% of the canvas. The fixture's opening view is closer than the national one (its 48 stations sit in one region), so the map is zoomed out below the national threshold first, where
// its dots crowd together as the register's do across the country.
for (const theme of ["dark", "light"] as const)
  test(`at national zoom the screen draws no ring, fades the stations not within it, and adds at most 10% of the canvas in ink (${theme})`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript((t) => localStorage.setItem("pgdt.theme", t), theme);
    await open(page, "/map?lang=en&t=4000");
    const map = page.locator(".maplibregl-map").first();
    const box = (await map.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    const zoom = async () => Number(await page.locator("[data-zoom]").first().getAttribute("data-zoom"));
    await expect
      .poll(async () => {
        if ((await zoom()) >= RING_FROM_ZOOM - 0.5) await page.mouse.wheel(0, 400);
        return zoom();
      })
      .toBeLessThan(RING_FROM_ZOOM - 0.5);
    await page.waitForTimeout(1200);
    const base = await captureMap(page);
    const before = await measure(page, base);
    await page.getByTestId("screen-button").click();
    await page.getByTestId("screen-value-0").fill("0");
    await page.getByTestId("screen-panel-close").click();
    const { n, w } = await countAt(4000, (v) => v > 0);
    expect(n).toBeGreaterThan(0);
    expect(n).toBeLessThan(w);
    await expect(page.getByTestId("screen-tag")).toBeVisible();
    await page.waitForTimeout(1200);
    const set = await measure(page, await captureMap(page), base);
    const added = (set.ink - before.ink) / set.pixels;
    console.log(
      `${theme}: zoom ${await zoom()}, ink ${before.ink} -> ${set.ink} of ${set.pixels}, changed ${set.changed}`,
    );
    // The screen is on the map (the faded stations changed pixels) and what it adds is within the rule. It draws no ring: a ring around each of the n stations within would add about
    // n times its circumference in ink (2 pi 7 px, some 44 px each), and what is added stays under a quarter of that (the edges where a faded dot meets a name or a border).
    expect(set.changed).toBeGreaterThan(0);
    expect(added).toBeLessThanOrEqual(MAX_INK_SHARE);
    expect(set.ink - before.ink).toBeLessThan((n * 2 * Math.PI * 7) / 4);
  });

// The Designer, 2026-11-18, on the phone: once a screen exists, the tag is the one screening row in the peek, in the flow directly under the scope head and above the time row. It is a 44 px
// row that opens the conditions, with the remove mark at its end, and it takes the Screen button's place. The condition in words is in the sheet's controls, under the peek. In Japanese the
// condition and "Hourly values are not validated." are two sentences.
for (const lang of ["en", "ja"] as const)
  test(`on a phone, once a screen is set, its one row in the peek is the tag, which opens the conditions: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "phone", "the phone's sheet");
    await open(page, `/map?lang=${lang}&t=4000&screen=all!net~bt~-1~1`);
    const sheet = page.getByTestId("dock-inspector");
    await expect(sheet).toHaveAttribute("data-snap", "peek");
    const rect = async (id: string) => (await page.getByTestId(id).first().boundingBox())!;
    const [head, row, time, area] = [
      // The scope head of the sheet: the compact scope bar (its figures, and the scope's name where one is shown).
      (await page.locator("[data-testid=scope-bar][data-compact=true]").boundingBox())!,
      await rect("screen-strip"),
      await rect("phone-time-row"),
      await sheet.boundingBox(),
    ];
    // In this order down the head, none laid over the next, and the row whole inside the sheet as it opens.
    expect(row.y).toBeGreaterThanOrEqual(head.y + head.height - 0.5);
    expect(time.y).toBeGreaterThanOrEqual(row.y + row.height - 0.5);
    expect(row.y + row.height).toBeLessThanOrEqual(area!.y + area!.height + 0.5);
    // One row for screening: 44 px tall, its count the target, its close at its end; no Screen button beside it.
    expect(row.height).toBeGreaterThanOrEqual(44);
    expect((await rect("screen-tag-open")).height).toBeGreaterThanOrEqual(44);
    const close = await rect("screen-tag-close");
    expect(close.height).toBeGreaterThanOrEqual(44);
    expect(close.x + close.width).toBeGreaterThan(row.x + row.width - 12);
    await expect(page.getByTestId("screen-button").filter({ visible: true })).toHaveCount(0);
    // The row opens the conditions.
    await page.getByTestId("screen-tag-open").first().click();
    await expect(page.getByTestId("screen-panel").first()).toHaveAttribute("data-sheet", "true");
    await page.getByTestId("screen-panel-close").first().click();
    // The condition in words is in the sheet's controls.
    const notValidated = SERVED_COPY["workbench"]![lang]["Screen, not validated"]!;
    const stop = lang === "ja" ? String.fromCharCode(0x3002) : ". ";
    await expect(page.getByTestId("screen-statement").getByTestId("screen-condition")).toContainText(
      `${stop}${notValidated}`,
    );
  });

// The Designer's rulings on the phone's peek with a screen set (2026-11-17 and 2026-11-18): the tag at the peek is kept as one row, on the shell spec's binding acceptance: a canvas of at
// least 200 px that no control covers, and a peek within 45% of the main area. The tag wraps and is never cut, and clearing the screen returns the peek to its height with none.
const canvasAndPeek = (page: Page) =>
  page.evaluate(() => {
    const sheet = document.querySelector('[data-testid="dock-inspector"]')!.getBoundingClientRect();
    const map = document.querySelector("[data-zoom]")!.getBoundingClientRect();
    // The main area as the dock measures it for its snaps: the dock's own frame.
    const main = document.querySelector('[data-testid="inspector-dock"]')!.getBoundingClientRect().height;
    return { canvas: sheet.top - map.top, peek: sheet.height, main };
  });
const peekAt = async (page: Page, url: string) => {
  await page.goto(url);
  await expect(page.getByTestId("map-region")).toBeVisible();
  await expect(page.getByTestId("dock-inspector")).toHaveAttribute("data-snap", "peek");
  await page.waitForTimeout(800);
  return canvasAndPeek(page);
};

for (const [width, height] of [
  [375, 812],
  [390, 844],
] as const)
  test(`at ${width} x ${height} with a screen set, the tag is whole in the peek, the peek is within 45% of the main area and the canvas keeps at least 200 px`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width, height });
    for (const lang of ["en", "ja"] as const) {
      // A count of two conditions under "Any condition" and a headroom caveat: the longest a tag and its statement are in the fixture.
      const { canvas, peek, main } = await peekAt(
        page,
        `/map?lang=${lang}&t=4000&screen=any!net~bt~-1~1!headroom~ge~1~`,
      );
      console.log(
        `${width} x ${height} ${lang}: peek ${peek} px of ${main} (${Math.round((peek / main) * 100)}%), canvas ${canvas} px`,
      );
      expect(canvas, lang).toBeGreaterThanOrEqual(200);
      expect(peek, lang).toBeLessThanOrEqual(main * 0.45);
      const sheet = (await page.getByTestId("dock-inspector").boundingBox())!;
      const line = page.getByTestId("screen-tag").first();
      const box = (await line.boundingBox())!;
      // Wrapped, never cut: no line runs out of its box, none is clamped or ellipsed, and the whole of it is inside the sheet as it opens.
      const cut = await line.evaluate((el) => {
        const s = getComputedStyle(el);
        return (
          el.scrollWidth > el.clientWidth + 1 ||
          el.scrollHeight > el.clientHeight + 1 ||
          s.textOverflow === "ellipsis" ||
          s.whiteSpace === "nowrap" ||
          (s.webkitLineClamp !== "none" && s.webkitLineClamp !== "")
        );
      });
      expect(cut, lang).toBe(false);
      expect(box.y + box.height, lang).toBeLessThanOrEqual(sheet.y + sheet.height + 0.5);
    }
  });

test("at 375 x 812, clearing the screen returns the peek to its height with no screen", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "the size is set here");
  await page.setViewportSize({ width: 375, height: 812 });
  const none = await peekAt(page, "/map?lang=en&t=4000");
  const set = await peekAt(page, "/map?lang=en&t=4000&screen=all!net~bt~-1~1");
  // With a screen the peek holds its row and the time row, and the selection head under them gives way, so the peek is another height.
  await expect(page.getByTestId("screen-strip")).toHaveCount(1);
  expect(set.peek).not.toBe(none.peek);
  await page.getByTestId("screen-tag-close").first().click();
  await expect(page.getByTestId("screen-strip")).toHaveCount(0);
  await expect.poll(async () => (await canvasAndPeek(page)).peek).toBe(none.peek);
  console.log(`peek with no screen ${none.peek} px, with one ${set.peek} px, canvas with one ${set.canvas} px`);
});

// The Designer's terms for the tag in the toolbar's strip (Zetrach-Solution/power-grid-dt-history#1545): it can be dismissed, and its two lines (the count and the condition) are readable at 390 px, wrapped and never cut.
for (const lang of ["en", "ja"] as const)
  test(`at 390 px the tag's two lines wrap and are never cut, and its close dismisses it: ${lang}`, async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "the size is set here");
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, `/map?lang=${lang}&t=4000&screen=all!net~bt~-1~1`);
    await page.getByTestId("dock-sheet-handle").click();
    await page.getByTestId("screen-tag").first().scrollIntoViewIfNeeded();
    for (const id of ["screen-tag", "screen-condition"]) {
      const line = page.getByTestId(id).first();
      await expect(line).toBeVisible();
      const seen = await line.evaluate((el) => {
        const s = getComputedStyle(el);
        const box = el.getBoundingClientRect();
        // Every ancestor that clips must hold the line across its width; the sheet scrolls, so only the width is asked.
        let clipped = false;
        for (let a = el.parentElement; a; a = a.parentElement) {
          if (getComputedStyle(a).overflowX === "visible") continue;
          const r = a.getBoundingClientRect();
          if (box.left < r.left - 1 || box.right > r.right + 1) clipped = true;
        }
        return {
          overflow: el.scrollWidth > el.clientWidth + 1,
          ellipsis: s.textOverflow === "ellipsis",
          nowrap: s.whiteSpace === "nowrap",
          clamp: s.webkitLineClamp !== "none" && s.webkitLineClamp !== "",
          clipped,
          left: box.left,
          right: box.right,
        };
      });
      expect(seen, id).toMatchObject({ overflow: false, ellipsis: false, nowrap: false, clamp: false, clipped: false });
      expect(seen.left, id).toBeGreaterThanOrEqual(0);
      expect(seen.right, id).toBeLessThanOrEqual(390);
    }
    // The condition is a sentence longer than the strip is wide: it wraps onto more than one line rather than running out.
    const lines = await page
      .getByTestId("screen-condition")
      .first()
      .evaluate((el) => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)));
    expect(lines).toBeGreaterThan(1);
    await page.getByTestId("screen-tag-close").first().click();
    await expect(page.getByTestId("screen-strip")).toHaveCount(0);
    expect(new URL(page.url()).searchParams.get("screen")).toBeNull();
  });

test("removing the first of two conditions leaves the second row showing the second condition's value", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop", "one width for the rows");
  await open(page, "/map?lang=en");
  await page.getByTestId("screen-button").click();
  await page.getByTestId("screen-value-0").fill("3");
  await page.getByTestId("screen-add").click();
  await page.getByTestId("screen-value-1").fill("7");
  await expect(page.getByTestId("screen-value-1")).toHaveValue("7");
  await page.getByTestId("screen-remove-0").click();
  // The surviving condition shifted into row 0: its field shows 7, what the tag and the address use, not the removed condition's 3.
  await expect(page.getByTestId("screen-value-0")).toHaveValue("7");
  await expect(page.getByTestId("screen-condition-1")).toHaveCount(0);
  expect(new URL(page.url()).searchParams.get("screen")).toContain("7");
  expect(new URL(page.url()).searchParams.get("screen")).not.toContain("3");
});
