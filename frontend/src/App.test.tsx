import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import App from "./App";

test("renders the shell: left panel, chat panel and Home guide", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
  expect(screen.getByRole("complementary", { name: /datasets/i })).toBeInTheDocument();
  expect(screen.getByRole("main", { name: /chat/i })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /welcome to insightiq/i })).toBeInTheDocument();
  expect(screen.getByPlaceholderText(/ask about your data/i)).toBeInTheDocument();
});
