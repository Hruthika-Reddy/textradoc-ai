import { render, screen } from "@testing-library/react";

import { ErrorBoundary } from "./ErrorBoundary";
import { isChunkLoadError, reloadOnce } from "./errorRecovery";

function Boom({ message }: { message: string }): never {
  throw new Error(message);
}

describe("ErrorBoundary", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {});
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a reload screen instead of a blank page", () => {
    render(
      <ErrorBoundary>
        <Boom message="undefined is not a function" />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.getByRole("button", { name: /reload/i })).toBeInTheDocument();
  });

  it("explains a page whose code could not be downloaded", () => {
    sessionStorage.setItem("documind:chunk-reload-at", String(Date.now()));
    render(
      <ErrorBoundary>
        <Boom message="Failed to fetch dynamically imported module: http://x/ChatPage.tsx" />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "This page didn't load",
    );
  });
});

describe("chunk load recovery", () => {
  it("recognises chunk load errors from each browser", () => {
    expect(
      isChunkLoadError(
        new TypeError("Failed to fetch dynamically imported module: /a.js"),
      ),
    ).toBe(true);
    expect(
      isChunkLoadError(new TypeError("Importing a module script failed.")),
    ).toBe(true);
    expect(isChunkLoadError(new Error("Loading chunk 42 failed."))).toBe(true);
    expect(
      isChunkLoadError(new Error("Cannot read properties of undefined")),
    ).toBe(false);
  });

  it("reloads at most once per 30 seconds", () => {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    };
    const reload = vi.fn();
    expect(reloadOnce(storage, reload, 1_000_000)).toBe(true);
    expect(reloadOnce(storage, reload, 1_010_000)).toBe(false);
    expect(reloadOnce(storage, reload, 1_040_000)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
