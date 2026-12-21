# The Banyan Courtyard demo

The premium dataset is fictional. The commands below target the existing `banyan-courtyard-demo` tenant in an approved DEV/demo database. **Obtain approval before running `--onboard`, `--apply`, or `--knowledge` against the deployed demo.** Keep `TEST_DATABASE_URL` dedicated to automated tests.

## Baseline and proposed records

The read-only count on 2026-12-16 used the repository-configured `DATABASE_URL`. Confirm that connection matches the DEV/demo database configured in Render before any hosted write.

| Records | Current count | Proposed changes |
| --- | ---: | --- |
| Rooms and categories | 12 rooms, 2 types | Keep 12 rooms. Add Courtyard Suite and reclassify rooms 205 and 206 if free of current and upcoming bookings. |
| Guests and reservations | 4 guests, 4 reservations | Add 80 fictional guests and 120 reservations. The fixtures include 84 checked-out, 6 checked-in and 30 upcoming reservations. |
| Stays | 0 | Add 90 stays, including 6 active. Room 203 stays available for the guided booking journey. |
| Menu and stock | 3 menu items, 3 stock items | Ensure 24 named menu items and 30 named stock items, reusing existing names and recipes. |
| Food orders | 0 | Add 100 historical orders and 6 active-stay orders across the kitchen queues. |
| Requests and tasks | 0 | Add 35 housekeeping and 15 maintenance requests, each with a task. |
| Billing | 0 invoices or payments | Add 90 invoices and 84 synthetic `manual_demo` settlements. The six active invoices remain drafts. |
| Feedback | 0 | Add 40 ratings tied to checked-out stays. |
| Knowledge | 2 ready sentence-transformers rows and 2 superseded deterministic rows | Switch the two known policies to FastEmbed and add six documents in one transaction. Superseded versions stay in the database. |
| Notifications | 1 | Add 30 synthetic in-app arrival notices. |
| Memberships | 5 | Ensure six active memberships for the specified Supabase identities. Existing memberships are preserved. |

The seed uses repeatable room and date allocation from a fixed random seed and an explicit `--as-of` date. It checks existing reservations before allocating rooms and writes operational fixtures in one database transaction. A repeat with the same date recognizes the completed dataset. A different date or incomplete premium batch requires review. The operation preserves existing reservations and keeps billing detail consistent with the same room-night and delivered-order sources used by checkout.

The property owns the room catalogue, guest records, inventory, menu and knowledge. Reservations link a tenant room and guest. Stays link reservations to tasks, orders, invoices and feedback. Orders link menu items and price snapshots through line items. Invoice lines tie room charges to the reservation and dining charges to delivered orders. Tasks optionally link a guest request and a verified department membership. The seed creates neither guest sessions nor agent execution records. Email, external payment calls, and outbox dispatch are absent from the bulk fixture path.

## Read-only preflight

From `backend`, run the offline plan and then inspect the approved target.

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --dry-run --as-of 2026-12-16
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --inspect
```

Use the actual planned demo date in the first apply. The target must be migrated to at least the repository's current Alembic head and contain the fictional base property. For an empty, approved local DEV database, use `python -m app.db.seed --basic-only` to create that property before onboarding.

## Controlled demo accounts

In the approved Supabase demo project, open **Authentication → Users → Add user → Create new user**. Enter each exact address below and set a unique password through the dashboard. Enable user auto-confirmation for these fictional addresses. Copy each user's UUID into the operator-only PowerShell session. Store passwords in the team's password manager and share them through its access controls.

| Supabase Auth user | StayOS role |
| --- | --- |
| `owner@stayos.example` | `owner` |
| `manager@stayos.example` | `manager` |
| `reception@stayos.example` | `reception` |
| `kitchen@stayos.example` | `kitchen` |
| `housekeeping@stayos.example` | `housekeeping` |
| `maintenance@stayos.example` | `maintenance` |

Keep public signup disabled under the demo project's Auth settings. The onboarding command validates each UUID and confirmed email against `auth.users` in that same Supabase database, then calls the existing StayOS membership service. The Auth settings and administrator workflow are described in the [Supabase Auth configuration](https://supabase.com/docs/guides/auth/general-configuration) and [Auth Admin create-user reference](https://supabase.com/docs/reference/javascript/auth-admin-createuser).

## Approved writes

Required configuration includes `DATABASE_URL`, which must be the approved DEV/demo connection, and `APP_ENV` set to `development`, `demo` or `staging`. Production and test targets are rejected for writes. Set `RAG_EMBEDDING_PROVIDER=fastembed`, `RAG_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2`, and `RAG_EMBEDDING_DIM=384` in the seed process and coordinate the same settings with the demo API. Use `RAG_PROVIDER=groq` and the existing `LLM_API` or `LLM_API_KEY` configuration for Groq inference. Ingestion verifies the ready documents against the known fictional policy checksums and aborts on an edited or unfamiliar document. Approved ingestion switches the ready policy set atomically. Verify the API and the ready documents both use `fastembed/all-MiniLM-L6-v2-384` before the demo.

```powershell
$demoAccounts = @(
  '--account', 'owner=<owner UUID>',
  '--account', 'manager=<manager UUID>',
  '--account', 'reception=<reception UUID>',
  '--account', 'kitchen=<kitchen UUID>',
  '--account', 'housekeeping=<housekeeping UUID>',
  '--account', 'maintenance=<maintenance UUID>'
)
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --onboard @demoAccounts
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --apply --as-of 2026-12-16 @demoAccounts
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --knowledge @demoAccounts
.\.venv\Scripts\python.exe -m app.db.premium_demo_seed --inspect
```

Validate that `--inspect` shows six active stays, the expected operation counts, and one version among ready knowledge documents. Run `--apply` again with the same date and confirm it reports `already_seeded`. In the six signed-in workspaces, verify the role in the profile and check that operational roles cannot open owner reports. Use the front desk to issue a new guest credential for a selected checked-in demo stay. This seed leaves QR credentials and agent actions to the normal application workflow.

## Day-of-demo arrival

The hosted history is already seeded. A walkthrough needs only one eligible arrival, which the planner finds using hotel-local time. Run the read-only plan from `backend` with `DATABASE_URL` set to the approved demo database. [Controlled data refresh](controlled-demo-reset.md)

```powershell
.\.venv\Scripts\python.exe -m app.db.premium_demo_journey
```

`use_existing_arrival` means reception has a ready reservation for today. `create_arrival` proposes one new synthetic guest and one reservation with the actual room rate. Review the room and hotel-local date from the plan and obtain approval before applying. For the verified December 17 plan, the exact command is below. A plan from a different local date requires fresh approval.

```powershell
.\.venv\Scripts\python.exe -m app.db.premium_demo_journey --apply --as-of 2026-12-17 --room 203
```

A replay on the same date reports `already_seeded`. Earlier reservations, room rates, invoices and payment records stay intact. As reception, locate the ready arrival, check in, and hand the guest the room QR and one-time code separately. Review the finalized folio, record only a `manual_demo` settlement, and check out. Verify that the old guest session is revoked and housekeeping receives the turnover task.

## Signed-in live walkthrough

Use the [live frontend](https://stay-os-eight.vercel.app/) and sign in with the operator-held demo passwords. Keep credentials and guest codes out of screenshots and logs.

1. Sign in as the owner. Open the executive overview and pick a date range that includes the seed dates. Check the revenue, collected payments, occupancy and operating metrics. Open Inventory, AI Knowledge, and Automation & Alerts from the workspace.
2. In a separate browser profile, sign in as the manager. Open the Operations Hub and inspect arrivals, departures, room readiness and the task queue. Assign a synthetic pending task. Verify that visiting `/owner/analytics` is denied.
3. As reception, open Reservations and select a seeded checked-in stay. Issue a one-time access code and open the room QR on a phone. Give the code separately from the permanent room QR card. The QR opens a locked guest page. Paste the latest code and verify the portal still opens after refresh. If access is rejected, confirm the room and ask reception to reissue the code. For a fresh reservation, use fictional guest details and the current arrival date.
4. Keep the guest and kitchen views open separately. Order an available demo item and review the draft charge before confirming. Advance it in the kitchen queue and watch the guest order status update. Try a towel request and a repair request, then complete them from the housekeeping and maintenance workspaces. Ask the concierge about breakfast and check the cited policy.
5. Return to reception, inspect the invoice, record a `manual_demo` settlement and check out. Verify the old guest session is denied and the room is queued for cleaning. Use the configured demo payment mode for this walkthrough.

## Reservation recovery dry run

Use the [live booking page](https://stay-os-eight.vercel.app/booking/banyan-courtyard-demo). These quotes came from the hosted inventory on December 18, 2026. Run a fresh search before a walkthrough because availability changes.

| Example | Requested hotel-local dates | Verified quote |
| --- | --- | --- |
| Four guests across two rooms | December 30, 2026 to January 1, 2027 | Two Standard rooms, ₹14,000 total |
| Four guests with an extra bed | December 30, 2026 to January 1, 2027 | One Deluxe room with one extra bed, ₹12,600 total |
| Nearby dates for 16 guests | December 18–20, 2026 | Closest option December 20–22, six rooms, ₹53,200 total |
| Four guests with one transfer | December 18, 2026 to January 1, 2027 | Two contiguous Deluxe segments, transfer December 20, ₹88,200 total |

The hosted database is on Alembic `0015`. The Banyan Courtyard has two shared extra beds. Each eligible Deluxe room can accept one bed at ₹800 per night, for a maximum of four guests. A quote needs bed stock for the entire stay. The maximum stay is 90 nights and nearby dates are searched within seven days of the requested arrival.

Select an option to compare nights, room allocations and the backend quote at checkout review. Ask the booking assistant to recommend rooms for four guests on the cross-year dates. The live Groq smoke returned the same two-room quote as the availability API. Stop at checkout review for a read-only demo.

For an authorized booking, reception can retrieve the room reservations by their shared group reference. Guest credentials, cancellation, check-in and folios operate per room. Agree on luggage handling and room readiness for a transfer. [Release verification](../PROGRESS.md#reservation-recovery-release)
