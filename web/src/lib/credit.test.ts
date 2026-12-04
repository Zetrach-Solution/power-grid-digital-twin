import { describe, expect, it } from "vitest";
import { creditHtml } from "./credit";

describe("the map credit", () => {
  it("turns a markdown link into an anchor that opens in a new tab and escapes the rest", () => {
    // cjk-ok-begin: ja-ui (the Japanese credit the map shows)
    expect(creditHtml("[地理院タイル](https://maps.gsi.go.jp/x)・境界 <b>")).toBe(
      '<a href="https://maps.gsi.go.jp/x" target="_blank" rel="noopener noreferrer">地理院タイル</a>・境界 &lt;b&gt;',
    );
    // cjk-ok-end
  });
  it("leaves a link that is not https as plain text", () => {
    expect(creditHtml("[x](javascript:alert(1))")).toBe("[x](javascript:alert(1))");
  });
});
