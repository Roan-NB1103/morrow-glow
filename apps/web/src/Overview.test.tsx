import { cleanup, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, describe, expect, it, vi } from "vitest";
import overview from "./fixtures/overview.json";
import { OverviewScreen } from "./Overview";

// fixtures/overview.json is the Control Plane's answer on the connectors' demo
// fixtures (dbt demo-2026-12-13 success and failure runs, dlt demo-2026-12-16).
function answer(body: unknown, status = 200) {
  const fetch = vi.fn(() => Promise.resolve(Response.json(body, { status })));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("OverviewScreen", () => {
  it("shows the layers, the newest dbt run and dlt load", async () => {
    const fetch = answer(overview);
    const { container } = render(<OverviewScreen />);
    expect(await screen.findByText("playground")).toBeTruthy();
    expect(fetch).toHaveBeenCalledWith("/api/v1/overview", expect.anything());
    const layers = screen.getAllByRole("listitem").slice(0, 3).map((li) => li.textContent);
    expect(layers).toEqual(["bronze 7 tables", "silver 8 tables", "gold 6 tables"]);
    expect(screen.getByText("test: 116 pass")).toBeTruthy();
    expect(screen.getByText("2026-12-13 12:43 UTC")).toBeTruthy();
    expect(screen.getByText("1797383743.51439")).toBeTruthy();
    expect(screen.getByText("1.4 s")).toBeTruthy();
    expect(screen.queryByText(/Problems/)).toBeNull();
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });

  it("says when a source is not configured and lists problems", async () => {
    const problem = { source: "dbt", dir: "build-0a0b0c0-0d0e0f0", artifact: "manifest.json", code: "invalid_json", message: "EOF" };
    answer({ ...overview, dbt: null, dlt: null, problems: [problem] });
    render(<OverviewScreen />);
    expect(await screen.findByText(/dbt run artifacts are not configured/)).toBeTruthy();
    expect(screen.getByText(/dlt load records are not configured/)).toBeTruthy();
    expect(screen.getByText("dbt build-0a0b0c0-0d0e0f0 manifest.json: EOF (invalid_json)")).toBeTruthy();
  });

  it("shows a problem response as an alert", async () => {
    answer({ type: "about:blank", title: "Forbidden", status: 403, detail: "Host not allowed.", code: "host_not_allowed" }, 403);
    render(<OverviewScreen />);
    expect((await screen.findByRole("alert")).textContent).toContain("Host not allowed. (host_not_allowed)");
  });
});
