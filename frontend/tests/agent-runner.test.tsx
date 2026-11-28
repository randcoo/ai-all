import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/app/App";

describe("Nexa interactive demo", () => {
  it("lets a human approve and publish findings", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<App />);

    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );

    expect(
      await screen.findByRole("heading", { name: "PR Reviews" }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("randcoo/ai-factory")).length).toBeGreaterThan(0);
    expect(await screen.findByText("GitHub polling")).toBeInTheDocument();

    const title = await screen.findByRole("heading", {
      name: "Validate token expiry before refreshing",
    });
    const card = title.closest("article");
    expect(card).not.toBeNull();
    await user.click(within(card!).getByRole("button", { name: /approve/i }));

    expect(await screen.findByText("Finding approved.")).toBeInTheDocument();
    const publish = await screen.findByRole("button", {
      name: /publish approved \(2\)/i,
    });
    await user.click(publish);

    expect(await screen.findByText("2 published.")).toBeInTheDocument();
    expect(window.confirm).toHaveBeenCalledWith(
      "Publish 2 approved findings as inline comments?",
    );
  });

  it("opens the new review form from the console", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );
    await user.click(
      await screen.findByRole("button", { name: /new review/i }),
    );

    expect(
      screen.getByRole("heading", { name: "Create a PR review" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Repository")).toBeInTheDocument();
    expect(screen.getByLabelText(/Head commit SHA/)).toBeInTheDocument();
  });
});
