import { expect, test } from "@playwright/test";

test("unauthenticated visitor is redirected to login and role routing enforces authorization", async ({
  page,
}) => {
  // 1. Unauthenticated redirect from restricted route -> /login?next=/owner/analytics
  await page.goto("/owner/analytics");
  await expect(page).toHaveURL(/\/login\?next=%2Fowner%2Fanalytics/);
  await expect(
    page.getByRole("heading", { name: "Staff & Owner Sign In" }),
  ).toBeVisible();

  // 2. Sign in as backend-verified manager -> lands on /manager with manager nav only
  await page.route("**/auth/v1/token**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ access_token: "pw-mgr-jwt" }),
    });
  });
  await page.route("**/api/v1/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        user_id: "00000000-0000-0000-0000-000000000010",
        email: "manager@banyan.example",
        memberships: [
          {
            hotel_id: "00000000-0000-0000-0000-000000000101",
            hotel_name: "The Banyan Courtyard (Demo)",
            hotel_slug: "banyan-courtyard-demo",
            role: "manager",
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/notifications**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], total: 2, limit: 1, offset: 0 }),
    });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("manager@banyan.example");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/manager$/);
  await expect(page.getByText("The Banyan Courtyard", { exact: true }).first()).toBeVisible();
  const sidebarNav = page.getByRole("navigation", {
    name: "Workspace navigation",
  });
  await expect(sidebarNav.getByRole("link", { name: "Manager Hub" })).toBeVisible();
  await expect(sidebarNav.getByRole("link", { name: "Reservations" })).toBeVisible();
  await expect(sidebarNav.getByRole("link", { name: "Overview & Analytics" })).toHaveCount(0);
  await expect(sidebarNav.getByRole("link", { name: "AI Knowledge" })).toHaveCount(0);

  // 3. Cross-role route protection: manager visiting /owner/analytics sees access denied
  await page.goto("/owner/analytics");
  await expect(page.getByText("Workspace access restricted")).toBeVisible();
  await page.getByRole("link", { name: "Return to my workspace" }).click();
  await expect(page).toHaveURL(/\/manager$/);

  // 4. Logout clears token and returns to /login
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  const storedToken = await page.evaluate(() =>
    window.sessionStorage.getItem("stayos_access_token"),
  );
  expect(storedToken).toBeNull();
});

test("kitchen login stores only a verified token and a protected API 401 expires the live session", async ({
  page,
}) => {
  await page.route("**/auth/v1/token**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ access_token: "pw-kitchen-jwt" }),
    });
  });

  let callCount = 0;
  await page.route("**/api/v1/me", async (route) => {
    callCount += 1;
    if (callCount === 1) {
      expect(route.request().headers().authorization).toBe("Bearer pw-kitchen-jwt");
      expect(await page.evaluate(() => sessionStorage.getItem("stayos_access_token"))).toBeNull();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user_id: "00000000-0000-0000-0000-000000000011",
          email: "chef@banyan.example",
          memberships: [
            {
              hotel_id: "00000000-0000-0000-0000-000000000101",
              hotel_name: "The Banyan Courtyard (Demo)",
              hotel_slug: "banyan-courtyard-demo",
              role: "kitchen",
            },
          ],
        }),
      });
      return;
    }
    await route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ code: "unauthenticated", message: "Expired" }),
    });
  });
  await page.route("**/api/v1/hotels", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "00000000-0000-0000-0000-000000000101",
            name: "The Banyan Courtyard (Demo)",
            role: "kitchen",
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/orders**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("chef@banyan.example");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/kitchen$/);
  const sidebarNav = page.getByRole("navigation", {
    name: "Workspace navigation",
  });
  await expect(sidebarNav.getByRole("link", { name: "Kitchen Queue" })).toBeVisible();
  await expect(sidebarNav.getByRole("link", { name: "Inventory" })).toBeVisible();
  await expect(sidebarNav.getByRole("link", { name: "Reservations" })).toHaveCount(0);

  await page.route("**/api/v1/hotels/*/inventory**", (route) => route.fulfill({
    status: 401, json: { code: "unauthenticated", message: "Expired" },
  }));
  await sidebarNav.getByRole("link", { name: "Inventory" }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fowner%2Finventory&expired=1/);
  await expect(
    page.getByText("Your session expired. Please sign in again."),
  ).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("stayos_access_token"))).toBeNull();
});

test("network failure surfaces actionable connectivity message instead of raw Failed to fetch", async ({
  page,
}) => {
  await page.route("**/api/v1/public/banyan-courtyard-demo/availability**", async (route) => {
    await route.abort("failed");
  });
  await page.goto("/booking/banyan-courtyard-demo");
  await page.getByRole("button", { name: "Search rooms" }).click();
  await expect(
    page.getByText("Unable to reach the StayOS server.", { exact: false }),
  ).toBeVisible();
});
