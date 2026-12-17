import { expect, test } from "@playwright/test";

test("a lost booking response replays the original request and key", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const roomId = "00000000-0000-0000-0000-000000000203";
  const attempts: { key: string; name: string; body: string }[] = [];

  await page.route("**/api/v1/public/banyan-courtyard-demo/availability?**", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    await route.fulfill({ json: {
      hotel_name: "The Banyan Courtyard (Demo)",
      currency: "INR",
      arrival_date: query.get("arrival"),
      departure_date: query.get("departure"),
      guests: Number(query.get("guests")),
      nights: 2,
      available_rooms: [{
        room_id: roomId, room_number: "203", room_type_name: "Deluxe", capacity: 3,
        nightly_rate_paise: 450050, nights: 2, estimated_total_paise: 900100,
      }],
    } });
  });

  await page.route("**/api/v1/public/banyan-courtyard-demo/reservations", async (route) => {
    const request = route.request();
    const payload = request.postDataJSON();
    attempts.push({ key: request.headers()["idempotency-key"], name: payload.guest_name, body: request.postData()! });
    if (attempts.length === 1) {
      await route.abort("failed");
      return;
    }
    if (payload.guest_name === "Different Demo") {
      await route.fulfill({ status: 422, json: { code: "validation", message: "Review guest details" } });
      return;
    }
    await route.fulfill({ json: {
      booking_reference: "STY-RECOVERED",
      hotel_name: "The Banyan Courtyard (Demo)",
      room_number: "203", room_type_name: "Deluxe",
      arrival_date: payload.arrival_date, departure_date: payload.departure_date,
      nights: 2, nightly_rate_snapshot: 450050, estimated_total_paise: 900100,
    } });
  });

  await page.goto("/booking/banyan-courtyard-demo");
  const confirm = page.getByRole("button", { name: "Confirm reservation" });
  const bookingAlert = page.locator("form").filter({ has: confirm }).getByRole("alert");
  await expect(confirm).toBeEnabled();
  await expect(page.getByText("₹4,500.5", { exact: true })).toBeVisible();
  await page.getByLabel("Guests", { exact: true }).fill("3");
  await expect(confirm).toBeDisabled();
  await page.getByLabel("Guests", { exact: true }).fill("2");

  const guestName = page.getByLabel("Full name");
  await guestName.fill("Asha Demo");
  await confirm.click();
  await expect(bookingAlert).toContainText("We couldn't verify your confirmation");
  await guestName.fill("Different Demo");
  await confirm.click();
  await expect(bookingAlert).toHaveText("Review guest details");
  await guestName.fill("Asha Demo");
  await confirm.click();

  await expect(page.getByRole("heading", { name: "Reservation Confirmed" })).toBeFocused();
  await expect(page.getByText("STY-RECOVERED")).toBeVisible();
  await expect(page.getByRole("button", { name: "Print booking confirmation" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(page.getByText("STY-RECOVERED")).toBeVisible();
  await expect(page.getByRole("button", { name: "Print booking confirmation" })).toHaveCount(0);
  expect(attempts).toHaveLength(3);
  expect(attempts[0].key).toBeTruthy();
  expect(attempts[1].key).not.toBe(attempts[0].key);
  expect(attempts[2]).toEqual(attempts[0]);
});
