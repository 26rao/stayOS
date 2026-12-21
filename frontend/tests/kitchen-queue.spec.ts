import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";

const hotel = "fixture-kitchen-hotel";
const base = `/api/v1/hotels/${hotel}/orders`;

function ticket(id: string, room: string, status = "placed") {
  return {
    id, room_number: room, guest_name: "Fictional guest", status,
    total_paise: 109000, created_at: "2026-12-21T14:01:03Z",
    items: [{ id: `${id}-item`, menu_item_name: "Banyan Breakfast Thali", quantity: 1 }],
  };
}

async function mockKitchenProfile(page: Page) {
  await page.addInitScript(() => sessionStorage.setItem("stayos_access_token", "kitchen-test-token"));
  await page.route("**/api/v1/me", (route) => route.fulfill({ json: {
    user_id: "fixture-kitchen", email: "kitchen@stayos.example",
    memberships: [{ hotel_id: hotel, hotel_name: "The Banyan Courtyard", hotel_slug: "banyan-courtyard-demo", role: "kitchen" }],
  } }));
  await page.route("**/notifications?**", (route) => route.fulfill({ json: { items: [], total: 0 } }));
}

test("the kitchen follows all active pages and refetches on order events and reconnect", async ({ page }) => {
  await mockKitchenProfile(page);
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket(`**/api/v1/ws/hotels/${hotel}?**`, (ws) => { sockets.push(ws); });
  const active = Array.from({ length: 100 }, (_, i) => ticket(`active-${i}`, "201"));
  active.push(ticket("reported-order", "105"));
  const history = [ticket("closed-order", "101", "delivered")];
  await page.route(`**${base}?**`, (route) => {
    const query = new URL(route.request().url()).searchParams;
    const scope = query.get("scope");
    expect(scope === "active" || scope === "history").toBeTruthy();
    const rows = scope === "active" ? active : history;
    const offset = Number(query.get("offset") ?? 0);
    const limit = Number(query.get("limit"));
    return route.fulfill({ json: { items: rows.slice(offset, offset + limit), total: rows.length } });
  });

  await page.goto("/staff/kitchen");
  await page.getByRole("button", { name: "Placed", exact: true }).click();
  const incoming = page.getByRole("region", { name: "Incoming" });
  const counter = page.locator("p").filter({ hasText: /^Incoming Tickets$/ }).locator("+p");
  await expect(incoming.getByText("Room 105", { exact: true })).toBeVisible();
  await expect(counter).toHaveText("101");
  await expect.poll(() => sockets.length).toBe(1);

  active.push(ticket("arrived-live", "106"));
  sockets[0].send(JSON.stringify({ type: "order.placed", event_id: "event-one", entity_id: "arrived-live" }));
  await expect(incoming.getByText("Room 106", { exact: true })).toBeVisible();
  await expect(counter).toHaveText("102");

  sockets[0].close();
  active.push(ticket("arrived-offline", "107"));
  await expect.poll(() => sockets.length).toBe(2);
  await expect(incoming.getByText("Room 107", { exact: true })).toBeVisible();
  await expect(counter).toHaveText("103");
});

test("a failed kitchen API read shows an unavailable count and recovers on retry", async ({ page }) => {
  await mockKitchenProfile(page);
  await page.routeWebSocket(`**/api/v1/ws/hotels/${hotel}?**`, () => undefined);
  let unavailable = true;
  await page.route(`**${base}?**`, (route) => {
    if (new URL(route.request().url()).searchParams.get("scope") === "history") {
      return route.fulfill({ json: { items: [], total: 0 } });
    }
    return unavailable
      ? route.fulfill({ status: 503, json: { code: "temporarily_unavailable", message: "Try again." } })
      : route.fulfill({ json: { items: [ticket("reported-order", "105")], total: 1 } });
  });

  await page.goto("/staff/kitchen");
  const error = page.getByRole("alert").filter({ hasText: "Could not refresh active tickets" });
  await expect(error).toBeVisible();
  await expect(page.getByText("Kitchen queue is clear")).toHaveCount(0);
  await expect(page.locator("p").filter({ hasText: /^Incoming Tickets$/ }).locator("+p")).toHaveText("—");

  unavailable = false;
  await error.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Room 105", { exact: true })).toBeVisible();
  await expect(error).toHaveCount(0);
});
