import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/app/App";

describe("Platform navigation", () => {
  it("opens global Settings and returns to Agent Runner", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /explore interactive demo/i }));
    await user.click(await screen.findByRole("button", { name: "Settings" }));

    expect(await screen.findByRole("heading", { name: "Settings" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Settings modules" })).toBeInTheDocument();

    await user.click(within(screen.getByRole("navigation", { name: "Platform modules" })).getByRole("button", { name: "Agent Runner" }));
    expect(await screen.findByRole("heading", { name: "PR Reviews" })).toBeInTheDocument();
  });

  it("hides the Agent Runner menu without blocking the direct route", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: /explore interactive demo/i }));
    await user.click(await screen.findByRole("button", { name: "Settings" }));
    await user.click(within(screen.getByRole("navigation", { name: "Settings modules" })).getByRole("button", { name: "Platform" }));
    await user.click(await screen.findByRole("button", { name: "Edit Agent Runner menu" }));
    await user.selectOptions(screen.getByLabelText("Value"), "false");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    const moduleNavigation = screen.getByRole("navigation", { name: "Platform modules" });
    await waitFor(() => expect(within(moduleNavigation).queryByRole("button", { name: "Agent Runner" })).not.toBeInTheDocument());

    await user.click(screen.getByRole("link", { name: "Nexa home" }));
    expect(await screen.findByRole("heading", { name: "PR Reviews" })).toBeInTheDocument();
  });

  it("keeps existing Reviews available when only Review execution is disabled", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: /explore interactive demo/i }));
    await user.click(await screen.findByRole("button", { name: "Settings" }));
    await user.click(await screen.findByRole("button", { name: "Disable Review execution" }));
    const dialog = await screen.findByRole("dialog", { name: "Disable Review execution" });
    await user.type(within(dialog).getByLabelText("Reason"), "Pause new Reviews only");
    await user.click(within(dialog).getByLabelText("Confirm Review execution change for global"));
    await user.click(within(dialog).getByRole("button", { name: "Disable Review execution" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    await user.click(within(screen.getByRole("navigation", { name: "Platform modules" })).getByRole("button", { name: "Agent Runner" }));
    expect(await screen.findByRole("heading", { name: "PR Reviews" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New review" })).toBeDisabled();
    expect(screen.getByText(/Existing Jobs and Findings remain available/)).toBeInTheDocument();
  });

  it("keeps existing Reviews available when the master module is disabled", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: /explore interactive demo/i }));
    await user.click(await screen.findByRole("button", { name: "Settings" }));
    await user.click(within(screen.getByRole("navigation", { name: "Settings modules" })).getByRole("button", { name: "Platform" }));
    await user.click(await screen.findByRole("button", { name: "Edit Agent Runner feature" }));
    const settingsDialog = await screen.findByRole("dialog", { name: "Edit Agent Runner feature" });
    await user.selectOptions(within(settingsDialog).getByLabelText("Value"), "false");
    await user.click(within(settingsDialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    await user.click(within(screen.getByRole("navigation", { name: "Platform modules" })).getByRole("button", { name: "Agent Runner" }));
    expect(await screen.findByRole("heading", { name: "PR Reviews" })).toBeInTheDocument();
    expect(screen.getAllByText(/Existing Jobs and Findings remain available/)).toHaveLength(2);
    expect(screen.getByRole("button", { name: "New review" })).toBeDisabled();
  });
});
