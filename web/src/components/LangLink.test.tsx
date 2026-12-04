import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { LangLink } from "./LangLink";

const href = (to: string, at: string) => {
  const html = renderToStaticMarkup(
    <MemoryRouter initialEntries={[at]}>
      <LangLink to={to}>go</LangLink>
    </MemoryRouter>,
  );
  return /href="([^"]*)"/.exec(html)?.[1];
};

describe("LangLink", () => {
  it("carries the language to the next route", () => {
    expect(href("/docs/method", "/map?lang=ja")).toBe("/docs/method?lang=ja");
  });
  it("keeps an anchor at the end of the address, after the language", () => {
    expect(href("/docs/method#map-colours", "/map?lang=en")).toBe("/docs/method?lang=en#map-colours");
  });
});
