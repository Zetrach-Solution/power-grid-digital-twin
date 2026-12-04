import { describe, expect, it } from "vitest";
import {
  AREA_LABELS,
  chooseNationalLabels,
  labelBox,
  NATIONAL_LEAST,
  type Box,
  type Candidate,
} from "./nationalLabels";

const view: Box = { left: 0, top: 0, right: 400, bottom: 330 };
const at = (id: string, x: number, y: number, width = 48): Candidate => ({
  city: AREA_LABELS.find((c) => c.id === id)!,
  at: [x, y],
  width,
  height: 14,
});

describe("the area labels", () => {
  it("are the ten utility areas of the file, the Tokyo area first, each keyed by its area code and placed inside Japan", () => {
    expect(AREA_LABELS.map((c) => c.id)).toEqual([
      "TEPCO",
      "KANSAI",
      "CHUBU",
      "KYUSHU",
      "HOKKAIDO",
      "TOHOKU",
      "CHUGOKU",
      "HOKURIKU",
      "SHIKOKU",
      "OKINAWA",
    ]);
    for (const c of AREA_LABELS) {
      expect(c.position[0]).toBeGreaterThan(122);
      expect(c.position[0]).toBeLessThan(146);
    }
  });
});

describe("which national names are drawn", () => {
  it("sets a name on its own side of the point and draws it", () => {
    const [c] = chooseNationalLabels([at("TEPCO", 200, 150)], view, [], []);
    expect(c!.side).toBe("E");
    expect(c!.box).toEqual(labelBox([200, 150], 48, 14, "E"));
  });

  it("drops the lower-priority name of two that meet, and never shrinks it", () => {
    const kept = chooseNationalLabels([at("KANSAI", 140, 150), at("TEPCO", 100, 150, 80)], view, [], []).map(
      (c) => c.city.id,
    );
    expect(kept).toContain("TEPCO");
    expect(kept).not.toContain("KANSAI");
  });

  it("drops a name that meets the search field, the legend chip or the credit, and keeps clear of them", () => {
    const search: Box = { left: 0, top: 0, right: 400, bottom: 40 };
    const kept = chooseNationalLabels(
      [
        at("TEPCO", 200, 150),
        at("KANSAI", 100, 150),
        at("CHUBU", 300, 150),
        at("HOKKAIDO", 250, 30),
        at("OKINAWA", 40, 120),
      ],
      view,
      [search],
      [],
    ).map((c) => c.city.id);
    expect(kept).not.toContain("HOKKAIDO");
    expect(kept).toEqual(expect.arrayContaining(["TEPCO", "KANSAI", "CHUBU"]));
  });

  it("never falls below three: names dropped only for meeting a box come back in priority order", () => {
    const everywhere: Box = { left: -10, top: -10, right: 500, bottom: 500 };
    const kept = chooseNationalLabels(
      [at("TEPCO", 200, 100), at("KANSAI", 100, 200), at("CHUBU", 300, 250), at("OKINAWA", 50, 300)],
      view,
      [everywhere],
      [],
    ).map((c) => c.city.id);
    expect(kept).toEqual(["TEPCO", "KANSAI", "CHUBU"]);
    expect(kept.length).toBe(NATIONAL_LEAST);
  });

  it("moves a name to its second side when a selection mark is where the first would be, and drops it if the second meets the mark too", () => {
    const first = labelBox([200, 150], 48, 14, "E");
    const mark: [number, number] = [(first.left + first.right) / 2, 150];
    const moved = chooseNationalLabels([at("TEPCO", 200, 150)], view, [], [mark]);
    expect(moved[0]!.side).toBe("W");
    const second = labelBox([200, 150], 48, 14, "W");
    const both = chooseNationalLabels(
      [at("TEPCO", 200, 150)],
      view,
      [],
      [mark, [(second.left + second.right) / 2, 150]],
    );
    expect(both).toEqual([]);
  });

  it("does not draw a name outside the map", () => {
    expect(chooseNationalLabels([at("OKINAWA", 399, 150)], view, [], [])[0]?.side).toBe("W");
    expect(chooseNationalLabels([at("OKINAWA", 500, 150)], view, [], [])).toEqual([]);
  });
});
