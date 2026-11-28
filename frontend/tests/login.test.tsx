import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../src/app/App";

describe("Nexa login", () => {
  it("stores a live API key only in session storage", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText("API key"), "test-key");
    await user.click(screen.getByRole("button", { name: /connect to nexa/i }));

    expect(sessionStorage.getItem("nexa.apiKey")).toBe("test-key");
    expect(localStorage.getItem("nexa.apiKey")).toBeNull();
    expect(await screen.findByText(/cannot reach the nexa api/i)).toBeInTheDocument();
  });
});
