import { expect, test } from "@playwright/test";

test("core StayOS user journey and generic login error hardening", async ({
  page,
}) => {
  const captureScreens = process.env.STAYOS_CAPTURE_SCREENSHOTS === "1";
  if (captureScreens) await page.emulateMedia({ reducedMotion: "reduce" });
  // 1. Public hospitality landing page (no internal operational route buttons)
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Intelligent hospitality. Automated operations." }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Book a Stay" }).first()).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Staff & Owner Sign In" }).first(),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Kitchen Queue" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Owner Analytics" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: /StayOS owner dashboard/ })).toBeAttached();
  if (captureScreens) {
    await page.getByRole("img", { name: /banyan tree shading/ }).evaluate((image: HTMLImageElement) => image.decode());
    await page.screenshot({ path: "../docs/screenshots/landing-desktop.png" });
  }

  // 2. Public booking search -> confirm reservation -> booking assistant
  await page.route("**/api/v1/public/banyan-courtyard-demo/availability**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        hotel_name: "Banyan Courtyard Demo",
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
            nightly_rate_paise: 450000,
            nights: 2,
            estimated_total_paise: 900000,
          },
        ],
      }),
    });
  });
  await page.route("**/api/v1/public/banyan-courtyard-demo/reservations", async (route) => {
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        id: "00000000-0000-0000-0000-000000000901",
        booking_reference: "STY-PW203",
        hotel_name: "Banyan Courtyard Demo",
        room_number: "203",
        room_type_name: "Deluxe Courtyard",
        arrival_date: "2026-12-20",
        departure_date: "2026-12-22",
        guests_count: 2,
        nightly_rate_snapshot: 450000,
        nights: 2,
        estimated_total_paise: 900000,
        status: "confirmed",
      }),
    });
  });

  await page.goto("/booking/banyan-courtyard-demo");
  await page.getByRole("button", { name: "Search rooms" }).click();
  await expect(page.getByText("Available Rooms (2 nights)")).toBeVisible();
  await page.getByLabel("Full name").fill("Asha Demo");
  await page.getByRole("button", { name: "Confirm reservation" }).click();
  await expect(page.getByText("Reservation Confirmed")).toBeVisible();
  await expect(page.getByText("STY-PW203")).toBeVisible();

  // 3. Guest QR access + credential exchange + guest concierge confirmation
  await page.route("**/api/v1/public/banyan-courtyard-demo/rooms/203/access-info", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        hotel_name: "Banyan Courtyard Demo",
        hotel_slug: "banyan-courtyard-demo",
        room_number: "203",
      }),
    });
  });
  await page.route("**/api/v1/guest/session/exchange", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        session_token: "pw-guest-token",
        csrf_token: "pw-csrf-token",
        expires_at: "2026-12-25T00:00:00Z",
        stay_id: "00000000-0000-0000-0000-000000000701",
        hotel_id: "00000000-0000-0000-0000-000000000101",
        hotel_name: "Banyan Courtyard Demo",
        room_number: "203",
      }),
    });
  });
  await page.route("**/api/v1/guest/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        stay_id: "00000000-0000-0000-0000-000000000701",
        hotel_id: "00000000-0000-0000-0000-000000000101",
        hotel_name: "Banyan Courtyard Demo",
        hotel_slug: "banyan-courtyard-demo",
        room_id: "00000000-0000-0000-0000-000000000203",
        room_number: "203",
        guest_name: "Asha Demo",
        arrival_date: "2026-12-20",
        departure_date: "2026-12-22",
        booking_reference: "STY-PW203",
        checked_in_at: "2026-12-20T09:00:00Z",
        expires_at: "2026-12-23T00:00:00Z",
      }),
    });
  });
  await page.route("**/api/v1/guest/menu**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "00000000-0000-0000-0000-000000000501",
            name: "Masala Chai",
            price_paise: 12500,
            available: true,
          },
          { id: "demo-dosa", name: "Masala Dosa", price_paise: 29000, available: true },
          { id: "demo-lassi", name: "Mango Lassi", price_paise: 19000, available: false },
        ],
      }),
    });
  });
  let submittedOrders = 0;
  const order = {
    id: "fixture-order", status: "placed", total_paise: 29000, created_at: "2026-12-20T12:00:00Z",
    items: [{ id: "fixture-line", menu_item_name: "Masala Dosa", quantity: 1, unit_price_snapshot: 29000, line_total_paise: 29000 }],
  };
  await page.route("**/api/v1/guest/orders**", async (route) => {
    if (route.request().method() === "POST") {
      submittedOrders += 1;
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      expect(route.request().postDataJSON()).toEqual({ items: [{ menu_item_id: "demo-dosa", quantity: 1 }] });
      return route.fulfill({ status: 201, json: order });
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: submittedOrders ? [{ ...order, status: "preparing" }] : [] }),
    });
  });
  await page.route("**/api/v1/guest/requests**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });
  await page.route("**/api/v1/guest/invoice", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "00000000-0000-0000-0000-000000000801",
        status: "draft",
        total_paise: 900000,
        paid_paise: 0,
        balance_due_paise: 900000,
        lines: [],
      }),
    });
  });
  let confirmedDining = false;
  await page.route("**/api/v1/guest/assistant/messages", async (route) => {
    const payload = route.request().postDataJSON();
    const dining = payload.message === "Order one masala chai";
    if (payload.confirm_action_id) {
      expect(payload.confirm_action_id).toBe("pw-confirm-chai");
      confirmedDining = true;
    }
    const pendingActions = dining ? [{
      action_id: "pw-confirm-chai", tool: "confirm_food_order", summary: "1 Masala Chai", total_paise: 12500, currency: "INR",
    }] : [];
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        run_id: "00000000-0000-0000-0000-000000000601",
        conversation_id: "00000000-0000-0000-0000-000000000602",
        status: dining ? "awaiting_confirmation" : payload.confirm_action_id ? "rejected" : "completed",
        reply: dining ? "Review your chai order." : payload.confirm_action_id ? "The order was declined." : "Breakfast is served from 7:30 AM to 10:30 AM.",
        clarifying_questions: [],
        pending_actions: pendingActions,
        tool_results: payload.confirm_action_id ? [{
          action_id: "pw-confirm-chai", tool: "confirm_food_order", status: "unauthorized", summary: {},
        }] : [],
        tool_calls_used: 1,
      }),
    });
  });

  await page.route("**/api/v1/guest/knowledge/query", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ query: "How do I connect to Wi-Fi?" });
    await route.fulfill({ json: {
      answer: "Select the BanyanGuest network.",
      abstained: false,
      citations: [{ chunk_id: "fixture-guide", title: "Dining and Amenities Guide", page: 2 }],
    } });
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/guest/access?hotel=banyan-courtyard-demo&room=203");
  const code = page.getByLabel("Stay access code");
  await code.fill("DEMO-CODE-203");
  await page.getByRole("button", { name: "Show code" }).click();
  await expect(code).toHaveAttribute("type", "text");
  await page.getByRole("button", { name: "Hide code" }).click();
  await expect(code).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Unlock guest portal" }).click();
  await expect(page).toHaveURL(/\/guest$/);
  await expect(page.getByText("Welcome, Asha Demo · Room 203")).toBeVisible();
  if (captureScreens) await page.screenshot({ path: "../docs/screenshots/guest-portal-mobile.png" });
  const guestNav = page.getByRole("navigation", { name: "Guest mobile navigation" });
  const guide = guestNav.getByRole("link", { name: "Guide" });
  await guide.click();
  await expect(guide).toHaveAttribute("aria-current", "location");
  await page.getByRole("button", { name: "How do I connect to Wi-Fi?" }).click();
  await expect(page.getByText("Select the BanyanGuest network.")).toBeVisible();
  await expect(page.getByText("Source: Dining and Amenities Guide (p.2)")).toBeVisible();
  await guestNav.getByRole("link", { name: "Concierge" }).click();
  await page
    .getByPlaceholder("e.g. What time is breakfast and please send extra towels")
    .fill("What time is breakfast?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(
    page.getByText("Breakfast is served from 7:30 AM to 10:30 AM."),
  ).toBeVisible();
  await page.getByLabel("Message the AI concierge").fill("Order one masala chai");
  await page.getByRole("button", { name: "Send" }).click();
  const confirmDining = page.getByRole("button", { name: "Confirm: 1 Masala Chai" });
  await expect(confirmDining).toBeEnabled();
  expect(confirmedDining).toBe(false);
  await confirmDining.click();
  await expect(page.getByText("The order was declined.")).toBeVisible();
  await expect(page.getByText("Room service order confirmed")).toHaveCount(0);
  expect(confirmedDining).toBe(true);

  await guestNav.getByRole("link", { name: "Dining" }).click();
  const diningImage = page.getByRole("img", { name: "Dosa, fruit and chai on a courtyard table" });
  await expect(diningImage).toBeVisible();
  await expect.poll(() => diningImage.evaluate((image) => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(page.getByRole("button", { name: "Add Mango Lassi" })).toBeDisabled();
  await page.getByRole("group", { name: "Menu categories" }).getByRole("button", { name: "Breakfast" }).click();
  await expect(page.getByRole("button", { name: "Add Mango Lassi" })).toHaveCount(0);
  await page.getByRole("button", { name: "Add Masala Dosa" }).click();
  await page.getByRole("button", { name: "Review order" }).click();
  expect(submittedOrders).toBe(0);
  await expect(page.getByRole("heading", { name: "Confirm your room service order" })).toBeVisible();
  if (process.env.STAYOS_CAPTURE_REFINEMENT === "1") {
    await page.locator("#dining").scrollIntoViewIfNeeded();
    await page.screenshot({ path: "../docs/screenshots/guest-dining-mobile.png" });
  }
  await page.getByRole("button", { name: "Confirm order", exact: true }).click();
  await expect(page.getByText("Your room service order has been sent to the kitchen.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Order progress" }).getByText("Preparing")).toHaveAttribute("aria-current", "step");

  // 4. Generic login error verification (must hide raw auth provider enumeration detail)
  await page.route("**/auth/v1/token**", async (route) => {
    await route.fulfill({
      status: 400,
      contentType: "application/json",
      body: JSON.stringify({
        error: "invalid_grant",
        error_description: "Email not confirmed for account",
      }),
    });
  });
  await page.goto("/login");
  await page.getByLabel("Email").fill("staff@example.com");
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("form [role='alert']")).toHaveText("Invalid email or password.");
  await expect(page.getByText("Email not confirmed")).toHaveCount(0);
});
