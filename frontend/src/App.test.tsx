import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "./App";

test("renders the shell: sidebar nav, nav links and the Home heading", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  expect(screen.getByRole("navigation", { name: /main/i })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /^datasets$/i })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /business definitions/i })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /what do you want to know/i })).toBeInTheDocument();
});
