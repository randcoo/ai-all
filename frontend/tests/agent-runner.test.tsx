import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../src/app/App";

describe("Nexa interactive demo", () => {
  it("lets a human approve and publish findings", async () => {
    const user = userEvent.setup();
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
    await user.click(within(card!).getByRole("button", { name: /^Approve$/ }));

    expect(await screen.findByText("Finding approved.")).toBeInTheDocument();
    const publish = await screen.findByRole("button", {
      name: /publish approved \(2\)/i,
    });
    await user.click(publish);

    const dialog = await screen.findByRole("dialog", {
      name: "Publish approved findings?",
    });
    await user.click(within(dialog).getByRole("button", { name: /^Publish$/ }));

    expect(await screen.findByText("2 published.")).toBeInTheDocument();
  });

  it("switches finding content between English Chinese and Korean", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );

    expect(
      await screen.findByRole("heading", {
        name: "Validate token expiry before refreshing",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "English" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(screen.getByRole("tab", { name: "简体中文" }));
    expect(
      await screen.findByRole("heading", { name: "刷新前验证令牌过期时间" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "한국어" }));
    expect(
      await screen.findByRole("heading", { name: "토큰 갱신 전 만료 시간 검증" }),
    ).toBeInTheDocument();
  });

  it("shows worker capacity and live status", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );

    expect(await screen.findByText("Review workers")).toBeInTheDocument();
    expect(await screen.findByText("2/2 online")).toBeInTheDocument();
    expect((await screen.findAllByTitle("idle")).length).toBe(1);
    expect(screen.getAllByText("busy")).toHaveLength(1);
  });

  it("approves and publishes a single finding", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );

    const title = await screen.findByRole("heading", {
      name: "Validate token expiry before refreshing",
    });
    const card = title.closest("article");
    await user.click(
      within(card!).getByRole("button", { name: "Approve + publish" }),
    );

    const dialog = await screen.findByRole("dialog", {
      name: "Approve and publish this finding?",
    });
    await user.click(
      within(dialog).getByRole("button", { name: "Approve + publish" }),
    );

    expect(await screen.findByText("1 published.")).toBeInTheDocument();
  });

  it("marks a finding for changes and submits a PR review", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(
      screen.getByRole("button", { name: /explore interactive demo/i }),
    );

    const title = await screen.findByRole("heading", {
      name: "Validate token expiry before refreshing",
    });
    const card = title.closest("article");
    await user.click(
      within(card!).getByRole("button", { name: /^Request changes$/ }),
    );
    expect(await screen.findByText("Changes requested.")).toBeInTheDocument();

    await user.click(
      await screen.findByRole("button", {
        name: "Request changes on PR (1)",
      }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "Submit a changes-requested review?",
    });
    await user.click(within(dialog).getByRole("button", { name: "Submit review" }));

    expect(
      await screen.findByText("Self-authored PR: posted as a comment review."),
    ).toBeInTheDocument();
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
