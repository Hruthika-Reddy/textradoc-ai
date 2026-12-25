import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { expect, it, vi } from "vitest";

import { RedirectIfAuthed } from "./RequireAuth";

vi.mock("@/hooks/useAuth", () => ({ useCurrentUser: () => ({ data: { id: "u" }, isLoading: false }) }));

function Where() {
  const { pathname, search } = useLocation();
  return <p>{pathname + search}</p>;
}

const open = (state?: object) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[{ pathname: "/register", state }]}>
        <Routes>
          <Route element={<RedirectIfAuthed />}>
            <Route path="/register" element={<p>form</p>} />
          </Route>
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

it("returns people to the page they came from, such as an invitation", () => {
  open({ from: "/invite?token=abc" });
  expect(screen.getByText("/invite?token=abc")).toBeTruthy();
});

it("opens the app when they came from nowhere in particular", () => {
  open();
  expect(screen.getByText("/app")).toBeTruthy();
});
