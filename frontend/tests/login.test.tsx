import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../src/app/App";

describe("Nexa login", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("stores a live API key only in session storage", async () => {
    vi.stubEnv("VITE_WORKSPACE_ID", "");
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText("API key"), "test-key");
    await user.click(screen.getByRole("button", { name: /connect to nexa/i }));

    expect(sessionStorage.getItem("nexa.apiKey")).toBe("test-key");
    expect(localStorage.getItem("nexa.apiKey")).toBeNull();
    expect(await screen.findByRole("heading", { name: "Agent Runner configuration is unavailable" })).toBeInTheDocument();
    expect(screen.getByText(/VITE_WORKSPACE_ID/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Settings" }));
    expect(await screen.findByRole("heading", { name: "Workspace configuration required" })).toBeInTheDocument();
  });
});
