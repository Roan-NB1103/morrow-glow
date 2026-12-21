import { cleanup, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import overview from "./fixtures/overview.json";
import { SECTIONS, sectionOf } from "./sections";

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(Response.json(overview))));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("App", () => {
  it("lists every screen and marks the current one", () => {
    render(<App />);
    const nav = screen.getByRole("navigation", { name: "Screens" });
    expect(nav.querySelectorAll("a")).toHaveLength(SECTIONS.length);
    expect(screen.getByRole("link", { current: "page" }).textContent).toBe("Overview");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Overview");
  });

  it("shows a planned screen from the location hash", () => {
    window.location.hash = "#/lineage";
    render(<App />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Lineage");
    expect(screen.getByText(/planned for the application frame/)).toBeTruthy();
  });

  it("has no accessibility violations (axe-core)", async () => {
    const { container } = render(<App />);
    await screen.findByText("Latest dbt run");
    // jsdom has no layout, so contrast cannot be computed here; the browser
    // end-to-end check covers it.
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });
});

describe("sectionOf", () => {
  it("falls back to Overview", () => {
    expect(sectionOf("#/nothing").id).toBe("overview");
    expect(sectionOf("").id).toBe("overview");
    expect(sectionOf("#metrics").id).toBe("metrics");
  });
});
