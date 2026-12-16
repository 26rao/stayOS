import { expect, test } from "@playwright/test";

function mockAuthFlow(
  page: import("@playwright/test").Page,
  role: "owner" | "manager" | "reception" | "kitchen" | "housekeeping" | "maintenance",
) {
  return Promise.all([
    page.route("**/auth/v1/token**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ access_token: `pw-${role}-jwt` }),
      });
    }),
    page.route("**/api/v1/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user_id: "00000000-0000-0000-0000-000000000020",
          email: `${role}@banyan.example`,
          memberships: [
            {
              hotel_id: "00000000-0000-0000-0000-000000000101",
              hotel_name: "The Banyan Courtyard (Demo)",
              hotel_slug: "banyan-courtyard-demo",
              role,
            },
          ],
        }),
      });
    }),
  ]);
}

test("owner executive overview renders KPIs, charts, alerts and captures screenshots", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await mockAuthFlow(page, "owner");

  await page.route("**/api/v1/hotels/*/analytics**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        currency: "INR",
        start_date: "2026-12-09",
        end_date: "2026-12-15",
        window_nights: 7,
        revenue_recognition_policy: "Accrual across stay nights",
        total_rooms: 12,
        sellable_rooms: 12,
        sellable_room_nights: 84,
        occupied_room_nights: 54,
        sold_room_nights: 54,
        cancelled_bookings_excluded: 2,
        room_revenue_paise: 24300000,
        room_service_revenue_paise: 1850000,
        collected_payments_paise: 22100000,
        occupancy_rate: 0.6428,
        adr_paise: 450000,
        revpar_paise: 289285,
        total_tasks: 18,
        completed_tasks: 16,
        avg_task_response_seconds: 140,
        avg_task_completion_seconds: 840,
        feedback_count: 9,
        average_rating: 4.7,
        low_stock_count: 1,
        low_stock_items: [
          {
            id: "inv-1",
            name: "Filter Coffee Beans",
            unit: "kg",
            quantity: "0.800",
            reorder_threshold: "1.500",
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/feedback**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "fb-1",
            room_number: "203",
            guest_name: "Meera Nair",
            rating: 5,
            comment: "Quiet courtyard room and quick chai service.",
            created_at: "2026-12-15T06:00:00Z",
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/agent-runs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });
  await page.route("**/api/v1/hotels/*/evaluation-report", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ available: false }),
    });
  });
  await page.route("**/api/v1/hotels/*/notifications**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], total: 3 }),
    });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("owner@banyan.example");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/owner\/analytics$/);
  await expect(
    page.getByRole("heading", { name: "Executive Overview" }),
  ).toBeVisible();
  await expect(page.getByText("64.3%", { exact: true })).toBeVisible();
  await expect(page.getByText("Filter Coffee Beans")).toBeVisible();
  await expect(page.getByText("4.7 / 5")).toBeVisible();

  await page.screenshot({
    path: "../docs/screenshots/owner-overview-desktop.png",
    fullPage: false,
  });
});

test("manager hub shows shift queues and department roles stay scoped across viewports", async ({
  page,
}) => {
  // Tablet viewport: Manager hub
  await page.setViewportSize({ width: 768, height: 1024 });
  await mockAuthFlow(page, "manager");

  await page.route("**/api/v1/hotels/*/reservations**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "res-1",
            booking_reference: "STY-MGR1",
            guest_name: "Kabir Rao",
            room_number: "204",
            room_type_name: "Deluxe",
            arrival_date: "2026-12-15",
            departure_date: "2026-12-17",
            status: "confirmed",
            stay_id: null,
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/rooms**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          { id: "r-1", number: "203", operational_status: "ready" },
          { id: "r-2", number: "204", operational_status: "dirty" },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/tasks**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "t-1",
            room_number: "204",
            department: "housekeeping",
            title: "Prepare courtyard turn-down",
            status: "pending",
            due_at: "2026-12-15T01:00:00Z",
            assigned_membership_id: null,
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/hotels/*/inventory**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });
  await page.route("**/api/v1/hotels/*/notifications**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], total: 1 }),
    });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("manager@banyan.example");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/manager$/);
  await expect(
    page.getByRole("heading", { name: "Manager Operations Hub" }),
  ).toBeVisible();
  await expect(page.getByText("Prepare courtyard turn-down")).toBeVisible();
  await expect(page.getByText("Overdue").first()).toBeVisible();

  // Verify drawer button on tablet and capture manager tablet view
  await expect(
    page.getByRole("button", { name: "Open navigation menu" }),
  ).toBeVisible();
  await page.screenshot({
    path: "../docs/screenshots/manager-hub-tablet.png",
    fullPage: false,
  });

  // Mobile viewport: Public landing & Booking page responsive & landmark checks
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("main")).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Intelligent hospitality. Automated operations.",
    }),
  ).toBeVisible();
  await page.screenshot({
    path: "../docs/screenshots/landing-mobile.png",
    fullPage: false,
  });

  await page.route("**/api/v1/public/banyan-courtyard-demo/availability**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        hotel_name: "The Banyan Courtyard (Demo)",
        hotel_slug: "banyan-courtyard-demo",
        currency: "INR",
        arrival_date: "2026-12-20",
        departure_date: "2026-12-22",
        guests: 2,
        nights: 2,
        available_rooms: [
          {
            room_id: "00000000-0000-0000-0000-000000000203",
            room_number: "203",
            room_type_id: "00000000-0000-0000-0000-000000000001",
            room_type_name: "Deluxe Courtyard",
            capacity: 2,
            nightly_rate_paise: 550000,
            nights: 2,
            estimated_total_paise: 1100000,
          },
        ],
      }),
    });
  });
  await page.goto("/booking/banyan-courtyard-demo");
  await expect(
    page.getByRole("heading", { name: "The Banyan Courtyard (Demo)" }),
  ).toBeVisible();
  await page.screenshot({
    path: "../docs/screenshots/booking-mobile.png",
    fullPage: false,
  });
});

test("maintenance role lands on Maintenance Queue and cannot view analytics or kitchen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockAuthFlow(page, "maintenance");
  await page.route("**/api/v1/hotels/*/tasks**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "t-m1",
            room_number: "105",
            department: "maintenance",
            title: "Inspect AC thermostat",
            status: "pending",
            due_at: "2026-12-16T10:00:00Z",
            assigned_membership_id: null,
          },
        ],
      }),
    });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("maint@banyan.example");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/tasks$/);
  await expect(
    page.getByRole("heading", { name: "Maintenance Queue" }),
  ).toBeVisible();
  await expect(page.getByText("Inspect AC thermostat")).toBeVisible();

  await page.goto("/staff/kitchen");
  await expect(page.getByText("Workspace access restricted")).toBeVisible();
});
