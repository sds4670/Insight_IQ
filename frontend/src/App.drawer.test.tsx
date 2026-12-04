import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import App from "./App";

// Force "mobile" so the sidebar is a drawer.
beforeEach(() => {
  window.matchMedia = ((q: string) => ({
    matches: true, media: q, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {},
    addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.fetch = vi.fn(() =>
    Promise.resolve({ ok: true, json: async () => [] } as Response)) as unknown as typeof fetch;
});

const hamburger = () => screen.getByRole("button", { name: /open menu/i });

test("drawer opens from the hamburger, moves focus in, sets aria + dialog role", async () => {
  render(<MemoryRouter><App /></MemoryRouter>);
  const h = hamburger();
  expect(h).toHaveAttribute("aria-expanded", "false");

  fireEvent.click(h);
  const dialog = await screen.findByRole("dialog", { name: /main/i });
  expect(dialog).toHaveAttribute("aria-modal", "true");
  expect(h).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(screen.getByRole("button", { name: /close menu/i })).toHaveFocus());
});

test("Escape closes the drawer and returns focus to the hamburger", async () => {
  render(<MemoryRouter><App /></MemoryRouter>);
  fireEvent.click(hamburger());
  const dialog = await screen.findByRole("dialog", { name: /main/i });
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", { name: /main/i })).not.toBeInTheDocument());
  expect(hamburger()).toHaveFocus();
});

test("clicking a nav item closes the drawer", async () => {
  render(<MemoryRouter><App /></MemoryRouter>);
  fireEvent.click(hamburger());
  await screen.findByRole("dialog", { name: /main/i });
  fireEvent.click(screen.getByRole("link", { name: /^ask$/i }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: /main/i })).not.toBeInTheDocument());
});
