import { expect, test } from "@playwright/test";

const hotel = "fixture-hotel";
const member = { hotel_id: hotel, hotel_name: "The Banyan Courtyard", hotel_slug: "banyan-courtyard-demo", role: "owner" };
const profile = { user_id: "fixture-owner", email: "owner@stayos.example", memberships: [member] };

for (const refreshAccepted of [true, false]) {
  test(`owner knowledge ${refreshAccepted ? "recovers a rotated session before loading and uploading" : "asks for sign-in after a revoked refresh"}`, async ({ page }) => {
    let refreshes = 0;
    let signedIn = false;
    let uploads = 0;
    await page.route("**/auth/v1/token?grant_type=**", (route) => {
      if (route.request().url().endsWith("=password")) {
        return route.fulfill({ json: { access_token: "first-fixture-access", refresh_token: "first-fixture-refresh", expires_in: 3600 } });
      }
      refreshes++;
      expect(route.request().postDataJSON()).toEqual({ refresh_token: "first-fixture-refresh" });
      return refreshAccepted
        ? route.fulfill({ json: { access_token: "rotated-fixture-access", refresh_token: "rotated-fixture-refresh", expires_in: 3600 } })
        : route.fulfill({ status: 400, json: { error: "invalid_grant" } });
    });
    await page.route("**/api/v1/me", (route) => {
      const authorization = route.request().headers().authorization;
      if (authorization === "Bearer rotated-fixture-access" || (!signedIn && authorization === "Bearer first-fixture-access")) {
        signedIn = true;
        return route.fulfill({ json: profile });
      }
      return route.fulfill({ status: 401, json: { code: "unauthenticated", message: "Expired" } });
    });
    await page.route("**/api/v1/hotels/**", (route) => route.fulfill({ json: { items: [], total: 0 } }));
    await page.route(`**/api/v1/hotels/${hotel}/knowledge/documents**`, (route) => {
      expect(route.request().headers().authorization).toBe("Bearer rotated-fixture-access");
      const doc = { id: "doc", title: "Banyan policy", filename: "policy.md", page_count: 1, chunk_count: 1,
        version: 1, embedding_model_version: "fastembed/all-MiniLM-L6-v2-384" };
      if (route.request().method() === "POST") {
        uploads++;
        expect(route.request().headers()["content-type"]).toMatch(/^multipart\/form-data; boundary=/);
        return route.fulfill({ status: 201, json: doc });
      }
      return route.fulfill({ json: { items: [doc] } });
    });
    await page.goto("/login");
    await page.getByLabel("Email").fill("owner@stayos.example");
    await page.getByLabel("Password").fill("synthetic-test-password");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForURL("**/owner/analytics");
    await page.goto("/owner/knowledge");
    if (refreshAccepted) {
      await expect(page.getByText("Banyan policy", { exact: true })).toBeVisible();
      await page.locator("#doc-file").setInputFiles({ name: "policy.md", mimeType: "text/markdown", buffer: Buffer.from("Isolated demo policy") });
      await page.getByRole("button", { name: "Upload & Index" }).click();
      await expect.poll(() => uploads).toBe(1);
      await expect(page.getByRole("button", { name: "Upload & Index" })).toBeDisabled();
    } else {
      await expect(page.getByText(/session expired.*sign in/i)).toBeVisible();
      await expect(page.locator("#doc-file")).toHaveCount(0);
    }
    expect(refreshes).toBe(1);
  });
}

test("guest access explains booking references without attempting an exchange", async ({ page }) => {
  let exchanges = 0;
  await page.route("**/api/v1/guest/session/exchange", (route) => { exchanges++; return route.abort(); });
  await page.goto("/guest/access");
  await page.getByLabel("Stay access code", { exact: true }).fill(" STY-A1B2C3D4 ");
  await page.getByRole("button", { name: "Unlock guest portal" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "This is your booking reference, not your guest access code." })).toBeVisible();
  expect(exchanges).toBe(0);
});
