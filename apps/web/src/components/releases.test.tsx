import "@testing-library/jest-dom/vitest";
import { expect, it, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Releases } from "./releases";
import { sample } from "@/lib/demo";
afterEach(cleanup);
it("filters and opens details for a failed release", async () => {
  const user = userEvent.setup();
  render(<Releases project="" rows={sample(0)} reset={() => {}} />);
  await user.selectOptions(
    screen.getByLabelText("Deployment status"),
    "Failed",
  );
  expect(screen.getAllByRole("row")).toHaveLength(2);
  await user.click(screen.getByRole("button", { name: /View docs-site/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent("cb17a43");
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
});
it("can recover from empty filters", async () => {
  const user = userEvent.setup(),
    reset = vi.fn();
  render(<Releases project="orbit-web" rows={sample(0)} reset={reset} />);
  await user.selectOptions(
    screen.getByLabelText("Deployment status"),
    "Failed",
  );
  await user.click(screen.getByText("Clear filters"));
  expect(reset).toHaveBeenCalledOnce();
});
