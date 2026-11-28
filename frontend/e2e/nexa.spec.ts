import { expect, test } from "@playwright/test";

test("human approval publishes only approved findings", async ({ page }) => {
  await page.goto("/?demo=1");

  await expect(page.getByRole("heading", { name: "PR Reviews" })).toBeVisible();
  await expect(page.getByText("randcoo/ai-factory").first()).toBeVisible();
  await expect(page.getByText("GitHub polling")).toBeVisible();

  const finding = page.locator("article").filter({
    hasText: "Validate token expiry before refreshing",
  });
  await page.getByRole("tab", { name: "简体中文" }).click();
  await expect(
    page.getByRole("heading", { name: "刷新前验证令牌过期时间" }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "English" }).click();

  await finding.getByRole("button", { name: "Approve + publish", exact: true }).click();
  const dialog = page.getByRole("dialog", {
    name: "Approve and publish this finding?",
  });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Approve + publish", exact: true }).click();
  await expect(page.getByText("1 published.")).toBeVisible();
});
