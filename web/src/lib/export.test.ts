import { describe, expect, it } from "vitest";
import { csvBlob } from "./export";

// The saved file starts with exactly one byte order mark, whether or not the text kept it, so a spreadsheet opens the Japanese names as UTF-8.
const bytes = async (text: string) => [...new Uint8Array(await csvBlob(text).arrayBuffer())];
const BOM = [0xef, 0xbb, 0xbf];

describe("csvBlob", () => {
  it("adds the byte order mark when the text has none", async () => {
    expect((await bytes("a,b")).slice(0, 4)).toEqual([...BOM, 0x61]);
  });
  it("does not double it", async () => {
    expect((await bytes(String.fromCharCode(0xfeff) + "a,b")).slice(0, 4)).toEqual([...BOM, 0x61]);
  });
});
