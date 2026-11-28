import { expect, test } from "@playwright/test";

test("human approval publishes only approved findings", async ({ page }) => {
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/?demo=1");

  await expect(page.getByRole("heading", { name: "PR Reviews" })).toBeVisible();
  await expect(page.getByText("randcoo/ai-factory").first()).toBeVisible();
  await expect(page.getByText("GitHub polling")).toBeVisible();

  const finding = page.locator("article").filter({
    hasText: "Validate token expiry before refreshing",
  });
  await finding.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Finding approved.")).toBeVisible();

  await page.getByRole("button", { name: "Publish approved (2)" }).click();
  await expect(page.getByText("2 published.")).toBeVisible();
});
