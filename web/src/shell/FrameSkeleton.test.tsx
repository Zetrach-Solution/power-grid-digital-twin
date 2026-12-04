import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FrameSkeleton } from "./FrameSkeleton";
import { defaultWidth } from "./inspectorSize";

describe("FrameSkeleton", () => {
  afterEach(() => vi.unstubAllGlobals());

  for (const innerWidth of [1100, 1366, 1536, 1920]) {
    it(`draws the inspector aside at the loaded inspector's default width at ${innerWidth}`, () => {
      vi.stubGlobal("window", {
        innerWidth,
        matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
      });
      const html = renderToStaticMarkup(<FrameSkeleton />);
      expect(html).toContain(`data-testid="frame-skeleton-aside"`);
      expect(html).toContain(`width:${defaultWidth(innerWidth)}px`);
    });
  }
});
