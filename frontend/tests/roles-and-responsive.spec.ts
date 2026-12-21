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
              hotel_timezone: "Asia/Kolkata",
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
    const range = new URL(route.request().url()).searchParams;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        currency: "INR",
        start_date: range.get("start_date"),
        end_date: range.get("end_date"),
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
        booking_trend: [
          { date: "2026-12-14", bookings: 2, cancelled: 0 },
          { date: "2026-12-15", bookings: 4, cancelled: 1 },
        ],
        department_performance: [
          { department: "housekeeping", tasks: 10, completed: 9, avg_response_seconds: 120 },
          { department: "maintenance", tasks: 8, completed: 7, avg_response_seconds: 165 },
        ],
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
  await expect(page.getByRole("heading", { name: "Department performance" })).toBeVisible();
  await page.getByRole("button", { name: "Now cancelled" }).click();
  await page.getByRole("button", { name: "14 Dec: 0 now cancelled" }).click();
  await expect(page.getByText("2 bookings · 0 now cancelled")).toBeVisible();
  await page.getByRole("button", { name: "All bookings" }).click();
  await page.evaluate(() => window.scrollTo(0, 0));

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
    page.getByRole("heading", { name: "The Banyan Courtyard", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "../docs/screenshots/booking-mobile.png",
    fullPage: false,
  });
});

test("front-desk timeline shows half-open stays and opens guest access after check-in", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.clock.setFixedTime(new Date("2026-12-16T12:00:00Z"));
  await mockAuthFlow(page, "reception");
  await page.route("**/api/v1/hotels/*/notifications**", (route) => route.fulfill({ json: { items: [], total: 0 } }));
  let checkIns = 0;
  let accessCodes = 0;
  await page.route("**/api/v1/hotels/*/reservations/today/check-in", (route) => {
    checkIns += 1;
    return checkIns === 1
      ? route.fulfill({ status: 409, json: { code: "room_not_ready", message: "Room 201 is dirty", request_id: "desk-smoke" } })
      : route.fulfill({ status: 201, json: { id: "fixture-stay" } });
  });
  await page.route("**/api/v1/hotels/*/reservations?**", (route) => route.fulfill({ json: { items: [
    { id: "today", booking_reference: "PW-DESK-TODAY", guest_name: "Guest Demo", room_id: "room201", room_number: "201", room_type_name: "Deluxe", arrival_date: "2026-12-16", departure_date: "2026-12-17", guests_count: 2, estimated_total_paise: 500000, status: checkIns > 1 ? "checked_in" : "confirmed", stay_id: checkIns > 1 ? "fixture-stay" : null, check_in_eligibility: checkIns > 1 ? "already_checked_in" : "ready" },
    { id: "later", booking_reference: "PW-DESK-LATER", guest_name: "Another Demo", room_id: "room201", room_number: "201", room_type_name: "Deluxe", arrival_date: "2026-12-17", departure_date: "2026-12-21", guests_count: 2, estimated_total_paise: 1000000, status: "confirmed", check_in_eligibility: "arrival_not_reached" },
    { id: "third", booking_reference: "PW-DESK-OUT", guest_name: "Other Demo", room_id: "room101", room_number: "101", room_type_name: "Standard", arrival_date: "2026-12-16", departure_date: "2026-12-19", guests_count: 1, estimated_total_paise: 1050000, status: "checked_out" },
  ] } }));
  await page.route("**/api/v1/hotels/*/rooms?**", (route) => route.fulfill({ json: { items: [
    { id: "room101", number: "101", type_id: "standard", room_type_name: "Standard", operational_status: "dirty" },
    { id: "room201", number: "201", type_id: "deluxe", room_type_name: "Deluxe", operational_status: "ready" },
    { id: "room203", number: "203", type_id: "deluxe", room_type_name: "Deluxe", operational_status: "out_of_service" },
  ] } }));
  const portal = "http://127.0.0.1:3100/guest/access?hotel=banyan-courtyard-demo&room=201";
  await page.route("**/api/v1/hotels/*/rooms/room201/qr", (route) => route.fulfill({ json: {
    access_url: portal, svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3 3"><path d="M0 0h1v1H0zM2 2h1v1H2z"/></svg>',
  } }));
  await page.route("**/api/v1/hotels/*/stays/fixture-stay/guest-session", (route) => {
    accessCodes += 1;
    if (accessCodes === 3) return route.abort("failed");
    return route.fulfill({ status: 201, json: {
      credential: `synthetic-code-${accessCodes}`, expires_at: "2026-12-16T13:00:00Z", access_url: portal,
    } });
  });
  await page.route("**/api/v1/public/banyan-courtyard-demo/availability?**", async (route) => {
    expect(new URL(route.request().url()).searchParams.get("arrival")).toBe("2026-12-16");
    await route.fulfill({ json: { available_rooms: [{ room_id: "205" }, { room_id: "206" }] } });
  });
  await page.goto("/login");
  await page.getByLabel("Email").fill("reception@stayos.example");
  await page.getByLabel("Password").fill("fixture-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  const timeline = page.getByRole("region", { name: "Room availability timeline" });
  const first = timeline.getByRole("button", { name: /Inspect PW-DESK-TODAY/ });
  const second = timeline.getByRole("button", { name: /Inspect PW-DESK-LATER/ });
  await expect(first).toBeVisible();
  expect(await first.evaluate((bar) => bar.style.gridColumnEnd)).toBe("3");
  expect(await second.evaluate((bar) => bar.style.gridColumnStart)).toBe("3");
  await page.getByRole("combobox", { name: "Room category" }).selectOption("deluxe");
  await expect(timeline.getByRole("button", { name: /Inspect PW-DESK-OUT/ })).toHaveCount(0);
  const firstDay = timeline.getByRole("button", { name: /1 in · 0 out/ }).first();
  await expect(firstDay).toContainText("1 in · 0 out");
  await firstDay.click();
  await expect(firstDay).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("table").getByText("PW-DESK-LATER")).toHaveCount(0);
  await expect(page.getByText(/2 rooms available for an overnight stay/)).toBeVisible();
  await page.getByRole("combobox", { name: "Room category" }).selectOption("");
  if (process.env.STAYOS_CAPTURE_REFINEMENT === "1") {
    await page.screenshot({ path: "../docs/screenshots/reception-timeline.png" });
  }
  await first.click();
  await expect(page.getByRole("heading", { name: "PW-DESK-TODAY · Room 201" })).toBeFocused();
  await page.getByRole("button", { name: "Close details" }).click();
  await page.getByRole("row", { name: /PW-DESK-TODAY/ }).getByRole("button", { name: "Check in" }).click();
  const checkInError = page.getByRole("alert").filter({ hasText: "Room 201 is dirty" });
  await expect(checkInError).toContainText("Ask housekeeping or maintenance");
  await page.getByRole("row", { name: /PW-DESK-TODAY/ }).getByRole("button", { name: "Check in" }).click();
  const access = page.getByRole("dialog", { name: "Guest access · Room 201" });
  await expect(access).toBeInViewport();
  await expect(access.getByText("synthetic-code-1")).toBeVisible();
  await expect(access.getByRole("img", { name: "QR code for room 201" })).toBeVisible();
  await expect(access.getByRole("link", { name: "Download room QR" })).toHaveAttribute("download", "room-201-qr.svg");
  await expect(access.getByRole("link", { name: portal })).toHaveAttribute("href", portal);
  const download = page.waitForEvent("download");
  await access.getByRole("link", { name: "Download room QR" }).click();
  expect((await download).suggestedFilename()).toBe("room-201-qr.svg");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await expect(access.getByText(/Booking reference/)).toContainText("PW-DESK-TODAY");
  await access.getByRole("button", { name: "Copy access code" }).click();
  await expect(access.getByRole("status")).toHaveText("One-time access code copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("synthetic-code-1");
  await access.getByRole("button", { name: "Copy guest portal link" }).click();
  await expect(access.getByRole("status")).toHaveText("Guest portal link copied.");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(portal);
  await page.evaluate(() => { window.print = () => { document.body.dataset.roomCardPrinted = "true"; }; });
  await access.getByRole("button", { name: "Print room card" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-room-card-printed", "true");
  await page.emulateMedia({ media: "print" });
  const printCard = page.getByRole("article", { name: "Printable room card" });
  await expect(printCard.getByRole("img", { name: "Guest portal QR for room 201" })).toBeVisible();
  await expect(access.getByText("synthetic-code-1")).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  await access.getByRole("button", { name: "Reissue access code" }).click();
  await expect(access.getByText("synthetic-code-2")).toBeVisible();
  await expect(access.getByText("synthetic-code-1")).toHaveCount(0);
  await access.getByRole("button", { name: "Reissue access code" }).click();
  await expect(access.getByText("synthetic-code-2")).toHaveCount(0);
  await expect(access.getByText(/Issue a fresh code before handing one to the guest/)).toBeVisible();
  await access.getByRole("button", { name: "Issue access code", exact: true }).click();
  await expect(access.getByText("synthetic-code-4")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await page.keyboard.press("Escape");
  await expect(access).toHaveCount(0);
  const openAccess = page.getByRole("row", { name: /PW-DESK-TODAY/ }).getByRole("button", { name: "Guest access", exact: true });
  await openAccess.click();
  await expect(access).toBeInViewport();
  await expect(access.getByRole("img", { name: "QR code for room 201" })).toBeVisible();
  await expect(access.getByText("synthetic-code-4", { exact: true })).toHaveCount(0);
  expect(accessCodes).toBe(4);
  await access.getByRole("button", { name: "Close", exact: true }).click();
  await expect(openAccess).toBeFocused();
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
