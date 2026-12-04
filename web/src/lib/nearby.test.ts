import { describe, expect, it } from "vitest";
import type { Unit } from "@/data/types";
import { basisChip, nearby, sameMunicipality } from "./nearby";

// The code follows the name here ("Town 1" is code 10001) unless a test says otherwise.
const u = (
  key: string,
  municipality: string | null,
  basis: string | undefined,
  area = "A",
  code?: string | null,
): Unit =>
  ({
    key,
    name: key,
    area,
    municipality,
    municipalityCode: code === undefined ? (municipality ? `1000${municipality.slice(-1)}` : null) : code,
    basis,
  }) as unknown as Unit;

const units = [
  u("A/1", "Town 1", "model estimate"),
  u("A/2", "Town 1", "built on a published flow"),
  u("A/3", "Town 2", "model estimate"),
  u("A/4", "Town 1", "model estimate"),
  u("B/1", "Town 1", "model estimate", "B"),
  u("A/5", "Town 1", "model estimate"),
];

describe("the nearby list", () => {
  it("is the other substations of the municipality in register order, never by value, each with its basis chip", () => {
    const n = nearby(units, "A/1", Float32Array.from([5, 90, 1, 20, 7, Number.NaN]))!;
    expect(n.rows.map((r) => r.unit.key)).toEqual(["A/2", "A/4"]);
    expect(n.rows.map((r) => r.chip)).toEqual(["published flow", "model estimate"]);
    expect(n.rows.map((r) => r.value)).toEqual([90, 20]);
  });
  it("keeps the register's order where it differs from both the value order and the name order", () => {
    const named = (key: string, name: string) => ({ ...u(key, "Town 1", "model estimate"), name }) as Unit;
    const four = [named("A/1", "Mid"), named("A/2", "Zeta"), named("A/3", "Alpha"), named("A/4", "Beta")];
    const n = nearby(four, "A/1", Float32Array.from([0, 50, 10, 90]))!;
    expect(n.rows.map((r) => r.unit.key)).toEqual(["A/2", "A/3", "A/4"]); // register
    expect(n.rows.map((r) => r.value)).not.toEqual([10, 50, 90]); // not by value
    expect(n.rows.map((r) => r.unit.name)).not.toEqual(["Alpha", "Beta", "Zeta"]); // not by name
  });
  it("groups on the municipality's code: two towns of one name in one area are two neighbourhoods", () => {
    const two = [
      u("A/1", "Ikeda", "model estimate", "A", "13001"),
      u("A/2", "Ikeda", "model estimate", "A", "27002"),
      u("A/3", "Ikeda", "model estimate", "A", "13001"),
    ];
    expect(nearby(two, "A/1", Float32Array.from([1, 2, 3]))!.rows.map((r) => r.unit.key)).toEqual(["A/3"]);
  });
  it("draws no list for a unit with no code, however many share its name", () => {
    const none = [u("A/1", "Town 1", "model estimate", "A", null), u("A/2", "Town 1", "model estimate", "A", null)];
    expect(nearby(none, "A/1", Float32Array.from([1, 2]))).toBeNull();
    const absent = [u("A/1", "Town 1", "model estimate", "A", null), u("A/2", "Town 1", "model estimate")];
    expect(nearby(absent, "A/1", Float32Array.from([1, 2]))).toBeNull();
  });
  it("counts the others with no value on this side, and leaves the substation itself and other areas out", () => {
    expect(nearby(units, "A/1", Float32Array.from([5, 90, 1, 20, 7, Number.NaN]))!.noValue).toBe(1);
    expect(
      nearby(units, "A/1", Float32Array.from([Number.NaN, Number.NaN, 1, Number.NaN, 7, Number.NaN]))!.rows,
    ).toEqual([]);
  });
  it("is not built at all where a row would have no chip, where there is no municipality, or no values", () => {
    const odd = [...units.slice(0, 1), u("A/9", "Town 1", undefined)];
    expect(nearby(odd, "A/1", Float32Array.from([1, 2]))).toBeNull();
    expect(nearby([u("A/1", null, "model estimate")], "A/1", Float32Array.from([1]))).toBeNull();
    expect(nearby(units, "A/1", undefined)).toBeNull();
  });
  it("maps the two served words to the two chips", () => {
    expect(basisChip("model estimate")).toBe("model estimate");
    expect(basisChip("built on a published flow")).toBe("published flow");
    expect(basisChip("something else")).toBeNull();
    expect(basisChip(undefined)).toBeNull();
  });
});

describe("the other substations of the municipality, with no value (the net-flow panel's context)", () => {
  it("lists the others of the same area and municipality code, in the register's order", () => {
    expect(sameMunicipality(units, "A/1").map((x) => x.key)).toEqual(["A/2", "A/4", "A/5"]);
  });
  it("needs no basis chip and no value, since it shows neither", () => {
    const odd = [...units.slice(0, 1), u("A/9", "Town 1", undefined)];
    expect(sameMunicipality(odd, "A/1").map((x) => x.key)).toEqual(["A/9"]);
  });
  it("goes by the code, never the name, and lists nothing for a unit with no code", () => {
    const two = [u("A/1", "Ikeda", "model estimate", "A", "27001"), u("A/2", "Ikeda", "model estimate", "A", "27002")];
    expect(sameMunicipality(two, "A/1")).toEqual([]);
    expect(sameMunicipality([u("A/0", "Town 1", "model estimate", "A", null), ...units], "A/0")).toEqual([]);
  });
});
