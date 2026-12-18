import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, test, vi } from "vitest";
import TopBar from "./components/TopBar";

function reply(data: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: async () => data } as Response);
}

test("adding a new project posts its name and reports the created project", async () => {
  globalThis.fetch = vi.fn(() => reply({ id: 9, name: "New Shop", is_default: false })) as unknown as typeof fetch;
  const onCreated = vi.fn();
  render(
    <MemoryRouter>
      <TopBar projects={[{ id: 1, name: "Default", is_default: true }]} projectId={1}
        onSwitch={vi.fn()} onCreated={onCreated} />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: /project/i }));
  fireEvent.change(screen.getByLabelText("New project name"), { target: { value: "New Shop" } });
  fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
  await waitFor(() => expect(onCreated).toHaveBeenCalledWith({ id: 9, name: "New Shop", is_default: false }));
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/projects", expect.objectContaining({
    method: "POST", body: JSON.stringify({ name: "New Shop" }),
  }));
});
