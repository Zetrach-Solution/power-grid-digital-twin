import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MapSkeleton, PanelSkeleton, Skeleton } from "./Skeleton";

describe("the loading pattern", () => {
  it("a skeleton block is hidden from assistive technology and still under reduced motion", () => {
    const html = renderToStaticMarkup(<Skeleton className="h-3" />);
    expect(html).toContain('aria-hidden="true"');
    expect(html).toContain("animate-pulse");
    expect(html).toContain("motion-reduce:animate-none");
  });

  it("a loading map and a loading panel are a busy status, with no spinner", () => {
    for (const html of [renderToStaticMarkup(<MapSkeleton />), renderToStaticMarkup(<PanelSkeleton />)]) {
      expect(html).toContain('role="status"');
      expect(html).toContain('aria-busy="true"');
      expect(html).toContain("sr-only");
      expect(html).not.toContain("animate-spin");
      expect(html).not.toContain("<svg");
    }
  });

  it("a panel shows the lines asked for, plus its title block", () => {
    const html = renderToStaticMarkup(<PanelSkeleton lines={3} />);
    expect(html.match(/animate-pulse/g)).toHaveLength(4);
  });

  it("a map slow to load offers one line and a retry, and only when asked to", () => {
    expect(renderToStaticMarkup(<MapSkeleton />)).not.toContain("slow-start");
    const html = renderToStaticMarkup(
      <MapSkeleton slow={{ line: "Slow.", retry: "Retry", onRetry: () => undefined }} />,
    );
    expect(html).toContain("Slow.");
    expect(html).toContain('data-testid="slow-start-retry"');
  });
});
