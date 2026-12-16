import { expect, test } from "@playwright/test";

test("landing motion respects preferences and releases smooth scrolling on navigation", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");

  const html = page.locator("html");
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toBeVisible();
  await expect(heading).toHaveCSS("transform", "none");
  await expect(html).not.toHaveClass(/\blenis\b/);

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(html).toHaveClass(/\blenis\b/);
  await page.keyboard.press("End");
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(html).not.toHaveClass(/\blenis\b/);
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(html).toHaveClass(/\blenis\b/);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(html).not.toHaveClass(/\blenis\b/);

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(html).toHaveClass(/\blenis\b/);
  await page.getByRole("banner").getByRole("link", { name: "Staff & Owner Sign In" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(html).not.toHaveClass(/\blenis\b/);
});
