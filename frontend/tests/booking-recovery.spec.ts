import { expect, test, type Page } from "@playwright/test";

test("limits arrival to the hotel date and checkout to the following day", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-21T20:00:00Z"));
  await page.route("**/api/v1/public/*/availability?**", (route) => route.fulfill({
    json: { hotel_name: "The Banyan Courtyard", timezone: "Asia/Kolkata", available_rooms: [] },
  }));
  await page.route("**/api/v1/public/*/booking-options?**", (route) => route.fulfill({ json: { options: [] } }));
  await page.goto("/booking/banyan-courtyard-demo");
  const arrival = page.getByLabel("Check-in", { exact: true });
  const departure = page.getByLabel("Check-out", { exact: true });
  await expect(arrival).toHaveAttribute("min", "2026-12-22");
  await arrival.fill("2026-12-21");
  await expect.poll(() => arrival.evaluate((input: HTMLInputElement) => input.validity.rangeUnderflow)).toBe(true);
  await arrival.fill("2026-12-22");
  await expect(departure).toHaveAttribute("min", "2026-12-23");
  await departure.fill("2026-12-22");
  await expect.poll(() => departure.evaluate((input: HTMLInputElement) => input.validity.rangeUnderflow)).toBe(true);
});

const slug = "banyan-courtyard-demo";
const firstDate = "2027-02-10";
const endDate = "2027-02-12";
const nearbyFirst = "2027-02-11";
const nearbyEnd = "2027-02-13";
const rooms = ["101", "102"].map((number) => ({
  room_id: "fixture-room-" + number,
  room_number: number, room_type_name: "Standard", capacity: 2, guests: 2,
  arrival_date: firstDate, departure_date: endDate, nightly_rate_paise: 350000,
  total_paise: 700000,
}));

async function mockSearch(page: Page) {
  const searchRequests: string[] = [];
  await page.route("**/api/v1/public/" + slug + "/availability?**", async (route) => {
    const q = new URL(route.request().url()).searchParams;
    const guests = Number(q.get("guests"));
    searchRequests.push([q.get("arrival"), q.get("departure"), guests].join(":"));
    await route.fulfill({ json: {
      hotel_name: "The Banyan Courtyard (Demo)", currency: "INR", arrival_date: q.get("arrival"),
      departure_date: q.get("departure"), guests, nights: 2,
      available_rooms: guests === 2 ? [{...rooms[0], nights: 2, estimated_total_paise: 700000}] : [],
    } });
  });
  await page.route("**/api/v1/public/" + slug + "/booking-options?**", async (route) => {
    const q = new URL(route.request().url()).searchParams;
    const options = q.get("arrival") === firstDate ? [
      { kind: "group", priority: "cheapest", arrival_date: firstDate, departure_date: endDate, rooms, total_paise: 1400000 },
      { kind: "flexible", priority: "closest_dates", arrival_date: nearbyFirst, departure_date: nearbyEnd,
        rooms: rooms.map((room) => ({...room, arrival_date: nearbyFirst, departure_date: nearbyEnd})), total_paise: 1400000 },
    ] : [];
    await route.fulfill({ json: { currency: "INR", options } });
  });
  return searchRequests;
}

async function recover(page: Page) {
  await page.goto("/booking/" + slug);
  await expect(page.getByRole("button", { name: "Confirm reservation" })).toBeEnabled();
  await page.getByLabel("Check-in", { exact: true }).fill(firstDate);
  await page.getByLabel("Check-out", { exact: true }).fill(endDate);
  await page.getByLabel("Guests", { exact: true }).fill("04");
  await expect(page.getByLabel("Guests", { exact: true })).toHaveValue("4");
  await page.getByRole("button", { name: "Search rooms" }).click();
  await expect(page.getByText("No single room fits 4 guests for the entire requested stay.")).toBeVisible();
}

test("selects and confirms the complete room allocation with an idempotent group request", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockSearch(page);
  const attempts: string[] = [];
  await page.route("**/api/v1/public/" + slug + "/booking-groups", async (route) => {
    const data = route.request().postDataJSON();
    attempts.push(route.request().headers()["idempotency-key"]);
    expect(data.guests).toBe(4);
    expect(data.expected_total_paise).toBe(1400000);
    expect(data.rooms.map((room: {guests: number}) => room.guests)).toEqual([2, 2]);
    if (attempts.length === 1) return route.abort("failed");
    await route.fulfill({ status: 200, json: {
      ...data, currency: "INR", booking_reference: "STG-FIXTURE", total_paise: 1400000,
      hotel_name: "The Banyan Courtyard",
      rooms: rooms.map((room, index) => ({ ...room, id: room.room_id, guests_count: 2,
        estimated_total_paise: room.total_paise, booking_reference: "STY-FIXTURE-" + index })),
    } });
  });
  await recover(page);
  await expect(page.getByText("2-room booking", {exact: true})).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm booking option" })).toHaveCount(0);
  await page.getByRole("button", { name: "Select this option" }).click();
  await page.getByLabel("Full name").fill("Group Demo");
  await page.getByRole("button", { name: "Confirm booking option" }).click();
  await expect(page.getByText(/couldn't verify your confirmation/)).toBeVisible();
  await page.getByRole("button", { name: "Confirm booking option" }).click();
  await expect(page.getByRole("heading", { name: "Booking confirmed" })).toBeFocused();
  await expect(page.getByText("STG-FIXTURE")).toBeVisible();
  await expect(page.getByText(/STY-FIXTURE-0/)).toBeVisible();
  expect(attempts).toHaveLength(2);
  expect(attempts[0]).toBeTruthy();
  expect(attempts[0]).toBe(attempts[1]);
});

test("uses suggested dates only after the guest chooses them", async ({ page }) => {
  const searches = await mockSearch(page);
  await recover(page);
  await expect(page.getByLabel("Check-in", { exact: true })).toHaveValue(firstDate);
  await page.getByRole("button", { name: "Use these dates" }).click();
  await expect(page.getByLabel("Check-in", { exact: true })).toHaveValue(nearbyFirst);
  await expect(page.getByLabel("Check-out", { exact: true })).toHaveValue(nearbyEnd);
  await expect(page.getByLabel("Guests", { exact: true })).toHaveValue("4");
  await expect(page.getByText("No bookable alternatives found")).toBeVisible();
  expect(searches).toContain(nearbyFirst + ":" + nearbyEnd + ":4");
});

test("groups equivalent rooms and reviews a quantity as one atomic booking", async ({ page }) => {
  const offers = ["206", "205", "207"].map((number) => {
    const rate = number === "207" ? 800000 : 725000;
    return { room_id: "suite-" + number, room_number: number, room_type_id: "suite", room_type_name: "Courtyard Suite",
      capacity: 4, nightly_rate_paise: rate, estimated_total_paise: 2 * rate, nights: 2, amenities: ["Wi-Fi"] };
  });
  await page.route(`**/api/v1/public/${slug}/availability?**`, (route) => {
    const dates = new URL(route.request().url()).searchParams;
    return route.fulfill({ json: { hotel_name: "The Banyan Courtyard (Demo)", currency: "INR", arrival_date: dates.get("arrival"),
      departure_date: dates.get("departure"), guests: 2, nights: 2, available_rooms: offers } });
  });
  await page.route(`**/api/v1/public/${slug}/booking-options?**`, (route) => route.fulfill({ json: { options: [] } }));
  await page.goto(`/booking/${slug}`);
  const grouped = page.getByRole("group", { name: "Choose a room category" });
  await expect(grouped.getByRole("radio")).toHaveCount(2);
  await expect(page.getByRole("heading", { name: "The Banyan Courtyard", exact: true })).toBeVisible();
  await expect(page.getByText("Fictional property", { exact: true })).toBeVisible();
  await expect(grouped.getByText("2 rooms available")).toBeVisible();
  await expect(grouped.getByText(/Room 205|Room 206/)).toHaveCount(0);
  await expect(grouped.getByText("₹7,250")).toBeVisible();
  await grouped.getByRole("combobox", { name: "Rooms", exact: true }).selectOption("2");
  await expect(page.getByText("₹14,500 combined per night")).toBeVisible();
  await expect(page.getByText("₹29,000 total")).toBeVisible();
  await expect(page.getByText("Courtyard Suite · Room 205 · 1 guest")).toBeVisible();
  await expect(page.getByText("Courtyard Suite · Room 206 · 1 guest")).toBeVisible();
  await page.route(`**/api/v1/public/${slug}/booking-groups`, async (route) => {
    const body = route.request().postDataJSON();
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(body.expected_total_paise).toBe(2900000);
    expect(body.rooms.map((room: { room_id: string; guests: number }) => [room.room_id, room.guests])).toEqual([["suite-205", 1], ["suite-206", 1]]);
    return route.fulfill({ status: 409, json: { code: "room_unavailable", message: "Room unavailable" } });
  });
  await page.getByLabel("Full name").fill("Synthetic Group");
  await page.getByRole("button", { name: "Confirm booking option" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "no longer available" })).toBeVisible();
});
