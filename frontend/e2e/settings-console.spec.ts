import { expect, test } from "@playwright/test";

test("Settings golden path handles conflicts, flags, snapshots, keyboard, and narrow screens", async ({ page }) => {
  let language = { value: "en", source: "default", etag: '"language-v1"' };
  let flag = { enabled: false, source: "default", etag: '"flag-v1"' };

  await page.addInitScript(() => sessionStorage.setItem("nexa.apiKey", "playwright-key"));
  await page.route("**/api/settings/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const json = (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });

    if (path.endsWith("/definitions")) {
      return json({
        settings: [
          {
            key: "agent_runner.review.default_language",
            namespace: "agent_runner",
            scope: "workspace",
            value_type: "enum",
            default: "en",
            description: "Default language for new reviews",
            sensitivity: "public",
            restart_required: false,
            read_only: false,
            schema_version: 1,
            allowed_values: ["en", "zh", "ko"],
            inherits_global: true,
          },
        ],
        feature_flags: [
          {
            code: "agent_runner.review.enabled",
            namespace: "agent_runner",
            default: false,
            description: "Allow Review execution",
            schema_version: 1,
          },
        ],
      });
    }
    if (path.endsWith("/effective")) {
      const key = url.searchParams.get("key");
      if (key === "platform.ui.menu.agent_runner.visible" || key === "platform.feature.agent_runner.enabled") {
        return json({
          key,
          effective_value: true,
          source: "default",
          schema_version: 1,
          is_override: false,
          etag: '"menu-v1"',
        });
      }
      return json({
        key,
        effective_value: language.value,
        source: language.source,
        schema_version: 1,
        is_override: language.source !== "default",
        etag: language.etag,
      });
    }
    if (path.endsWith("/feature-flags")) {
      return json({
        feature_flags: [
          {
            code: "agent_runner.review.enabled",
            effective_value: flag.enabled,
            source: flag.source,
            schema_version: 1,
            is_override: flag.source !== "default",
            etag: flag.etag,
          },
        ],
      });
    }
    if (path.endsWith("/feature-flags/agent_runner.review.enabled")) {
      flag = { enabled: true, source: "global", etag: '"flag-v2"' };
      return json({
        code: "agent_runner.review.enabled",
        effective_value: true,
        source: "global",
        schema_version: 1,
        is_override: true,
        etag: '"flag-v2"',
      });
    }
    if (/\/workspaces\/[^/]+\/agent_runner\.review\.default_language$/.test(path)) {
      const ifMatch = request.headers()["if-match"];
      if (ifMatch === '"language-v1"') {
        language = { value: "zh", source: "global", etag: '"language-v2"' };
        return json({
          type: "urn:nexa:problem:settings.version_conflict",
          title: "Settings version conflict",
          status: 409,
          code: "settings.version_conflict",
          detail: "Another user changed this Setting.",
        }, 409);
      }
      language = { value: "ko", source: "workspace", etag: '"language-v3"' };
      return json({
        key: "agent_runner.review.default_language",
        effective_value: "ko",
        source: "workspace",
        schema_version: 1,
        is_override: true,
        etag: '"language-v3"',
      });
    }
    if (path.endsWith("/snapshots")) {
      return json({
        workspace_id: "workspace-1",
        settings: [
          {
            key: "agent_runner.review.default_language",
            effective_value: language.value,
            source: language.source,
            schema_version: 1,
            is_override: language.source !== "default",
            etag: language.etag,
          },
        ],
        feature_flags: [
          {
            code: "agent_runner.review.enabled",
            effective_value: flag.enabled,
            source: flag.source,
            schema_version: 1,
            is_override: flag.source !== "default",
            etag: flag.etag,
          },
        ],
        created_at: "2026-11-30T10:00:00Z",
      });
    }
    return json({ detail: `Unexpected Settings request: ${path}` }, 404);
  });

  await page.goto("/#/settings");
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();

  const settingTrigger = page.getByRole("button", { name: "Edit Default review language" });
  await settingTrigger.click();
  let dialog = page.getByRole("dialog", { name: "Edit Default review language" });
  await expect(dialog.getByLabel("Value")).toBeFocused();
  await dialog.getByLabel("Value").selectOption("ko");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Another user changed this Setting.");
  await expect(dialog.getByLabel("Value")).toHaveValue("ko");
  await dialog.getByRole("button", { name: "Keep my draft" }).click();
  await expect(dialog.getByRole("alert")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText("ko", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Enable Review execution" }).click();
  dialog = page.getByRole("dialog", { name: "Enable Review execution" });
  await dialog.getByLabel("Reason").fill("Enable the review pilot");
  await dialog.getByLabel("Confirm Review execution change for global").check();
  await dialog.getByRole("button", { name: "Enable Review execution" }).click();
  await expect(page.getByRole("button", { name: "Disable Review execution" })).toBeVisible();

  await page.getByRole("button", { name: "Preview snapshot" }).click();
  const snapshot = page.getByRole("dialog", { name: "Configuration snapshot" });
  await expect(snapshot.getByText("ko", { exact: true })).toBeVisible();
  await expect(snapshot.getByText(/Existing Review Jobs keep their immutable snapshots/)).toBeVisible();
  await snapshot.getByRole("button", { name: "Close", exact: true }).click();

  await settingTrigger.click();
  dialog = page.getByRole("dialog", { name: "Edit Default review language" });
  await expect(dialog.getByLabel("Value")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(settingTrigger).toBeFocused();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("navigation", { name: "Settings modules" })).toBeVisible();
  const hasHorizontalOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  expect(hasHorizontalOverflow).toBe(false);
});
