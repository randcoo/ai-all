import { execFileSync } from "node:child_process";
import { expect, test } from "@playwright/test";

const databaseUrl = process.env.NEXA_E2E_POSTGRES_URL;
const python = process.env.NEXA_E2E_PYTHON;

test("loads and edits a canonical Final Finding through the live PostgreSQL API", async ({ page }) => {
  test.skip(!databaseUrl || !python, "Set NEXA_E2E_POSTGRES_URL and NEXA_E2E_PYTHON for PostgreSQL acceptance");
  execFileSync(python!, ["scripts/seed_final_finding_console.py"], {
    cwd: "../backend",
    env: { ...process.env, PYTHONPATH: "../backend", DATABASE_URL: databaseUrl },
  });
  await page.addInitScript(() => sessionStorage.setItem("nexa.apiKey", "playwright-key"));
  await page.goto("/#/agent-runner");

  await expect(page.getByRole("heading", { name: "PR Reviews" })).toBeVisible();
  const detailPanel = page.locator(".detail-panel");
  await expect(detailPanel.getByRole("heading", { name: "example/repository" })).toBeVisible();
  await expect(detailPanel.getByText("1 actionable issue")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Reject expired tokens" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New review" })).toHaveCount(0);

  const card = page.locator("article").filter({ hasText: "src/auth.py" });
  const approved = page.waitForResponse((response) =>
    response.url().endsWith("/final-findings/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45/decision") && response.request().method() === "POST",
  );
  await card.getByRole("button", { name: "Approve", exact: true }).click();
  expect((await approved).status()).toBe(200);
  await expect(detailPanel.getByRole("button", { name: "Publish approved (1)" })).toBeVisible();

  await card.getByRole("button", { name: "Edit", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Edit finding" });
  await dialog.locator('input[value="Reject expired tokens"]').fill("Reject stale tokens");
  const saved = page.waitForResponse((response) =>
    response.url().endsWith("/final-findings/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45") && response.request().method() === "PATCH",
  );
  await dialog.getByRole("button", { name: "Save finding" }).click();
  const response = await saved;
  expect(response.status()).toBe(200);
  expect(response.headers()["if-match"]).toBeUndefined();
  expect(response.request().headers()["if-match"]).toMatch(/^".+"$/);
  expect((await response.json()).severity).toBe("p1");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Reject stale tokens" })).toBeVisible();

  const persisted = await fetch(`${process.env.NEXA_E2E_API_URL}/api/agent-runner/v1/final-findings/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45`, {
    headers: { "X-API-Key": "playwright-key" },
  });
  expect(persisted.status).toBe(200);
  const savedFinding = await persisted.json();
  expect(savedFinding.title).toBe("Reject stale tokens");

  const findingUrl = `${process.env.NEXA_E2E_API_URL}/api/agent-runner/v1/final-findings/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45`;
  const concurrent = await fetch(findingUrl, {
    method: "PATCH",
    headers: { "X-API-Key": "playwright-key", "Content-Type": "application/json", "If-Match": persisted.headers.get("etag")! },
    body: JSON.stringify({ title: "Concurrent reviewer update" }),
  });
  expect(concurrent.status).toBe(200);

  await card.getByRole("button", { name: "Edit", exact: true }).click();
  await dialog.locator('input[value="Reject stale tokens"]').fill("My conflicting draft");
  const conflict = page.waitForResponse((response) =>
    response.url().endsWith("/final-findings/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45") && response.request().method() === "PATCH",
  );
  await dialog.getByRole("button", { name: "Save finding" }).click();
  expect((await conflict).status()).toBe(409);
  await expect(dialog.getByRole("heading", { name: "Concurrent reviewer update" })).toBeVisible();
  await expect(dialog.locator('input[value="My conflicting draft"]')).toBeVisible();
  await dialog.getByRole("button", { name: "Keep my draft" }).click();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByRole("heading", { name: "Concurrent reviewer update" })).toBeVisible();
  const unchanged = await fetch(findingUrl, { headers: { "X-API-Key": "playwright-key" } });
  expect((await unchanged.json()).title).toBe("Concurrent reviewer update");
});
