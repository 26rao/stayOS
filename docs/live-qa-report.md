# StayOS live acceptance audit

Audit date **December 18, 2026**. Property time zone **Asia/Kolkata**. Browser automation used Chromium desktop and iPhone 13 emulation at 390 × 664, plus Microsoft Edge (Chromium) for independent guest and access-gate checks. The app and API were hosted, and the assistant used real Groq. No mocks were used for these results. Native computer use could not initialize because its kernel assets path was unavailable. The sign-in handoff used six separate visible Playwright contexts, and the guest context was separate.

[Hosted app](https://stay-os-eight.vercel.app/) · [Hosted API readiness](https://stayos-api-p5sf.onrender.com/health/ready) · [Demo runbook](premium-demo.md)

| PASS | FAIL | BLOCKED | NOT TESTED | NOT APPLICABLE | Total |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 76 | 1 | 36 | 0 | 0 | 113 |

The matrix combines the original hosted audit and direct retests through December 21. The initial harness lost its authentication contexts during an HTTP 502 outage. Later runs verified all six staff roles and the room 204 and room 105 workflows. The multi-turn AI and real-time cases are tracked separately below.

## Acceptance matrix

### Public homepage

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| PUB-01 | Loads without errors or broken images | PASS | Live Chromium mobile. One heading, 3 loaded images, no broken assets or page exceptions. |
| PUB-02 | Animations and scrolling are smooth | PASS | Desktop Chromium moved through 33 positions to 1,100 px. Median and maximum frame gaps were 17 ms during the sampled animation. |
| PUB-03 | Book a Stay opens booking | PASS | Clicked the live CTA and reached /booking/banyan-courtyard-demo. |
| PUB-04 | Staff & Owner Sign In opens login | PASS | Clicked the live CTA and reached /login. |
| PUB-05 | Internal administrative links are absent | PASS | No owner, manager, or staff href was exposed. /guest/access was a public QR-help route. |
| PUB-06 | Mobile layout has no horizontal overflow | PASS | 390 px viewport and 390 px document. |

### Customer booking

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| BK-01 | Two guests and two nights return rooms | PASS | December 30–January 1 returned 7 rooms from the hosted API. |
| BK-02 | Photos, amenities, capacity and prices display | PASS | Mobile showed 7 room images, 7 capacity labels, amenity copy and the ₹3,500 Standard rate returned by the API. |
| BK-03 | Past dates and invalid checkout dates are rejected | FAIL | QA-002. Past dates returned rooms and offered checkout. Reversed dates were rejected by the browser and HTTP 400. |
| BK-04 | Changing dates refreshes availability | PASS | December 31–January 2 returned 5 rooms after the previous 7-room search. |
| BK-05 | Four guests receive multi-room recommendations | PASS | December 30–January 1 showed two Standard rooms for ₹14,000 and no base-capacity single room. |
| BK-06 | Extra-bed options display the charge | PASS | Displayed ₹800 nightly and ₹12,600 for the tested Deluxe room and two nights. |
| BK-07 | Alternative dates preserve stay duration | PASS | Three live suggestions for 16 guests retained two nights. Closest was December 20–22 at ₹55,100. |
| BK-08 | Long stay returns continuous or split coverage | PASS | December 20–January 19 returned a continuously available Standard room. The separate 14-night test returned two adjoining segments. |
| BK-09 | Split stay discloses transfer dates | PASS | UI stated one room change and both segment dates, with a December 27 transfer and ₹88,200 total. |
| BK-10 | Booking review shows allocation and total | PASS | Two rooms at two guests each. Review matched the ₹14,000 live quote. |
| BK-11 | Confirmed synthetic booking returns reference | PASS | Hosted assistant confirmed STY-96F373DF and returned the same reference on replay. |
| BK-12 | Printable booking confirmation works | BLOCKED | Requires an approved confirmed booking in the checkout flow. |
| BK-13 | Overlapping searches exclude the booked room | PASS | A read-only comparison used an existing confirmed synthetic reservation. The live API excluded room 102 for December 18–20 and offered it for the adjacent December 20–21 stay. Both searches returned HTTP 200. |

### Public AI assistant

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| AI-01 | Breakfast is grounded and cited | PASS | HTTP 200, search_policy executed, 07:30–10:30 with Dining, Wi-Fi & Housekeeping Guide v3 p.1. |
| AI-02 | Check-in policy is relevant | PASS | HTTP 200, search_policy executed, 14:00 check-in and 11:00 checkout with Guest Stay Policies & Check-in Guide v3 p.1. |
| AI-03 | AI checks live availability | PASS | check_availability and search_booking_options both executed against hosted inventory. |
| AI-04 | AI recommends a valid four-guest stay | PASS | Returned 2+2 group, single-suite availability and two eligible Deluxe extra-bed options for December 23–25. |
| AI-05 | AI quote matches deterministic API | PASS | Same dates, rooms and allocations. Group ₹14,000 and Deluxe ₹12,600 matched the booking API. |
| AI-06 | No reservation without explicit confirmation | PASS | Real Groq prepared a ₹14,000 action and returned awaiting_confirmation. No token was submitted and the hosted synthetic reservation count stayed 0. The separate four-turn case also left 0 rows. |
| AI-07 | Unknown information is handled without hallucination | PASS | Declined to invent the nonexistent rooftop observatory PIN. |

### Owner dashboard

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| OWN-01 | Login redirects to executive overview | BLOCKED | Requires an authenticated owner context. |
| OWN-02 | Revenue and collected payments are visible | PASS | Authorized analytics returned recognized room revenue and collected payments. |
| OWN-03 | Occupancy, ADR and RevPAR display correctly | PASS | Live analytics returned occupancy 52.38%, ADR ₹4,647.73 and RevPAR ₹2,434.52. |
| OWN-04 | 7/14/30-day analytics filters update | BLOCKED | Requires an authenticated owner context. |
| OWN-05 | Booking trends and revenue charts load | BLOCKED | Requires an authenticated owner context. |
| OWN-06 | Guest feedback and operational metrics appear | PASS | Authorized endpoints returned response metrics and 40 feedback records. |
| OWN-07 | Actual stock quantities appear | PASS | The owner inventory API returned actual stock quantities for 30 items. |
| OWN-08 | Low-stock alerts appear | BLOCKED | Requires an authenticated owner context. |
| OWN-09 | AI Knowledge shows hotel documents | PASS | The owner index returned eight active documents, including policy v4. |
| OWN-10 | Automation & Alerts shows notifications | PASS | The owner alerts API returned 87 actual notifications at the time. |
| OWN-11 | Logout works | BLOCKED | Requires an authenticated owner context. |

### Manager dashboard

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| MGR-01 | Login redirects to Manager Hub | BLOCKED | Requires an authenticated manager context. |
| MGR-02 | Today's arrivals and departures appear | BLOCKED | Requires an authenticated manager context. |
| MGR-03 | Room readiness and occupancy are distinct | BLOCKED | Requires an authenticated manager context. |
| MGR-04 | Pending and overdue tasks appear | BLOCKED | Requires an authenticated manager context. |
| MGR-05 | Manager can assign a synthetic task | BLOCKED | Requires manager session and hosted approval for the assignment. |
| MGR-06 | Department queues are accessible | PASS | The manager could read bookings, rooms and the operational tasks queue. |
| MGR-07 | Owner-only financial analytics are denied | PASS | The manager received HTTP 403 from owner analytics and knowledge. |
| MGR-08 | Inventory is read-only where required | BLOCKED | Requires an authenticated manager context. |

### Reception and check-in

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| REC-01 | New customer reservation appears | BLOCKED | Requires authenticated reception and an approved booking. |
| REC-02 | Search by booking reference | BLOCKED | Requires an authenticated reception context. |
| REC-03 | Room timeline displays reserved nights correctly | BLOCKED | Requires an authenticated reception context. |
| REC-04 | Date navigation and room-category filters work | BLOCKED | Requires an authenticated reception context. |
| REC-05 | Future arrival check-in is denied | BLOCKED | Requires an authenticated reception context. |
| REC-06 | Dirty or occupied room shows actionable reason | BLOCKED | Requires an authenticated reception context. |
| REC-07 | Eligible ready reservation checks in | PASS | Eligible room 204 checked in on the prior approved hosted journey. |
| REC-08 | Status changes to Checked In | PASS | Room 204 became an active checked-in stay and permitted guest issuance. |
| REC-09 | Room QR generation | PASS | The room 204 QR SVG decoded to the expected HTTPS URL. |
| REC-10 | QR download and portal-link copy | PASS | The actual room 204 drawer passed download and clipboard checks. |
| REC-11 | One-time credential issued | PASS | Hosted reception issuance returned HTTP 201 for rooms 204 and 105. |
| REC-12 | Search by shared group reference | BLOCKED | Requires approved group and reception session. |
| REC-13 | Group rooms check in separately | BLOCKED | Requires eligible group rooms, reception session and approval. |

### Mobile guest portal

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| GST-01 | Room QR resolves on mobile | PASS | Room 203 live deep link loaded in iPhone 13 emulation, 390 × 664, HTTP 200. |
| GST-02 | QR alone does not unlock private services | PASS | Fresh mobile Chromium showed only the credential gate. Edge reached the same gate and a credentialed /guest/me fetch returned HTTP 401 unauthenticated. |
| GST-03 | Invalid access code is denied | PASS | Live exchange returned HTTP 401, unauthenticated, with a safe invalid-or-used message. |
| GST-04 | Valid code activates guest session | PASS | Hosted mobile Chromium exchanged fresh codes for rooms 204 and 105. |
| GST-05 | Used code cannot be exchanged twice | PASS | The hosted exchange rejected a used code with HTTP 401. |
| GST-06 | Correct room and stay information appears | PASS | The guest profile returned the correct room, stay and booking. |
| GST-07 | Stay, Concierge, Dining, Requests and Invoice work | BLOCKED | Requires an approved, valid one-time credential and a guest session. |
| GST-08 | Cross-room private guest access is denied | BLOCKED | Requires an approved, valid one-time credential and a guest session. |
| GST-09 | Guest session persists after refresh | PASS | Room 105 returned the same guest identity after reload with HTTP 200. |

### Guest AI concierge

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| CON-01 | Hotel policy answer includes citations | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| CON-02 | Creates a real towel request | PASS | Real Groq persisted one approved towel request for room 204. |
| CON-03 | Towel request appears in guest history | PASS | The room 204 guest received the request and its completion update. |
| CON-04 | Creates a maintenance request | PASS | Groq executed create_service_request for room 105 and persisted one repair. |
| CON-05 | Multi-intent handles information and services | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| CON-06 | Paid order requires confirmation | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| CON-07 | Declining leaves no paid order | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| CON-08 | Reports actual results without invented success | PASS | The repair tool result matched the persisted guest request and staff task. |

### Dining and kitchen

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| DIN-01 | Guest menu images and actual prices | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| DIN-02 | Unavailable menu item cannot be ordered | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| DIN-03 | Cart quantity and total update | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| DIN-04 | Confirmed order appears in kitchen | PASS | The room 105 ticket appeared in the deployed Placed lane and active API. |
| DIN-05 | Kitchen advances permitted order states | PASS | Kitchen advanced the order through Accepted, Preparing, Ready and Delivered. |
| DIN-06 | Guest sees progress without refreshing | PASS | The guest recovered Preparing on reconnect and saw Ready and Delivered automatically. |
| DIN-07 | Delivered order appears on invoice | PASS | The folio added the delivered ₹1,090 order exactly once. |
| DIN-08 | Kitchen is denied owner financial analytics | PASS | The kitchen role received HTTP 403 from owner analytics. |

### Housekeeping

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| HSK-01 | Towel request appears in queue | PASS | The previous room 204 towel request reached the housekeeping queue. |
| HSK-02 | Room and task details match | PASS | The room 204 towel task matched its guest request and stay. |
| HSK-03 | Staff advance allowed task states | PASS | Housekeeping advanced the room 204 towel request to completion. |
| HSK-04 | Guest sees completed request | PASS | The room 204 guest received the task completion event. |
| HSK-05 | Cleaning updates room readiness | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |

### Maintenance

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| MNT-01 | Repair request appears in queue | PASS | Maintenance received the matching room 105 task and task.created event. |
| MNT-02 | Priority and urgency filters work | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| MNT-03 | Assigned issue can be resolved | PASS | Maintenance assigned, progressed and completed the room 105 repair. |
| MNT-04 | Guest receives status changes | PASS | The guest automatically received task.transitioned and loaded the completed repair. |
| MNT-05 | Restricted department actions denied | PASS | Both departments received HTTP 403 from the other's restricted task list. |

### Billing and checkout

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| BIL-01 | Room-night charges match the quote | PASS | The room 105 room-night line matched its confirmed ₹10,500 price. |
| BIL-02 | Delivered food appears as line item | PASS | The room 105 invoice contained one ₹1,090 delivered-order line. |
| BIL-03 | Extra-bed charge is correct | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| BIL-04 | Invoice total equals its line items | PASS | The room-night and order line summed to ₹11,590. |
| BIL-05 | Printable folio works | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| BIL-06 | manual_demo settlement succeeds | PASS | A single manual_demo settlement marked the room 105 folio paid at zero balance. |
| BIL-07 | Checkout completes | PASS | Normal room 105 checkout returned HTTP 200. |
| BIL-08 | Old guest session is revoked | PASS | Checkout revoked three sessions and the guest profile returned HTTP 401. |
| BIL-09 | Room cannot check in again until cleaned | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |
| BIL-10 | Housekeeping receives turnover task | PASS | The turnover task appeared in the authorized API and the room became dirty. |
| BIL-11 | Completed transactions reflect in owner analytics | BLOCKED | Requires the authenticated role or guest session and the approved synthetic workflow. |

### Automation and security

| ID | Check | Status | Live evidence or blocker |
| --- | --- | --- | --- |
| SEC-01 | QStash outbox schedule is active | PASS | Active schedule and HTTP 200 provider delivery at 17:00:05 UTC. |
| SEC-02 | Overdue-task callback succeeds | PASS | HTTP 200 provider delivery at 17:00:01 UTC. |
| SEC-03 | Low-stock callback succeeds | PASS | HTTP 200 provider delivery at 12:01:08 UTC. |
| SEC-04 | Daily arrival-reminder callback succeeds | PASS | HTTP 200 provider delivery at 08:01:03 UTC. |
| SEC-05 | Repeated callback does not duplicate notifications | PASS | Real 06:01 and 12:01 UTC low-stock callbacks both returned HTTP 200. All four items continuously below threshold had exactly one same-day alert each. The sample covers repeated scheduled execution. |
| SEC-06 | Logged-out access to private dashboards is denied | PASS | Anonymous Edge reached /login from /owner/analytics, /manager, /staff/reservations, /staff/kitchen and /staff/tasks. |
| SEC-07 | Manager/staff denied owner-only reports | PASS | The manager and kitchen accounts received HTTP 403 from owner analytics. |
| SEC-08 | Incorrect login returns safe error | PASS | Synthetic nonexistent account got a Supabase HTTP 400 and visible alert. Login did not redirect. |
| SEC-09 | Sensitive credentials are absent from UI and browser logs | BLOCKED | Authenticated credential and diagnostics check requires manual sign-in and an authorized guest session. |

## Additional acceptance scenarios

### Public AI booking state — FAIL

The deployed browser and an independent hosted API run each reused one conversation ID across all four messages. The real `openai/gpt-oss-120b` browser run found a same-date suite. The API run also returned the ₹14,000 group and ₹12,600 Deluxe quotes. In both runs turns 2, 3 and 4 returned HTTP 200 with `status=needs_clarification` and zero pending actions. The assistant requested the dates and party size again, then forgot the lead guest after it received their details. Date, party-size and room-preference edits in the same API conversation also led to requests for previously supplied details. Hosted run rows had nonzero prompt and completion tokens for all ten API messages. No booking rows were created for the synthetic address. [Browser conversation evidence](screenshots/live-qa/assistant-context-loss.png)

A separate one-message request supplied all the fields and returned HTTP 200, `awaiting_confirmation`, `prepare_booking_option=pending_confirmation`, ₹14,000, and zero reservations for its synthetic address before and after. The explicit-confirmation gate worked in that scenario.

### Guest connectivity and mobile — PARTIAL

The exact exchange route accepted credentialed CORS preflight from Vercel with HTTP 200 and an origin match. The unapproved origin received HTTP 400 with no allow-origin header. On mobile Chromium, the QR route resolved and an intentionally invalid code returned a handled HTTP 401 from the real exchange. Edge rendered the same gate and a credentialed `/guest/me` fetch returned the expected unauthenticated 401. Neither browser logged an API transport failure in these requests. Render readiness returned HTTP 200 with PostgreSQL, Redis, pgvector and `btree_gist` healthy. These checks reached a warm service.

The reported transport error with a **valid credential** remains unverified. A valid exchange is needed to inspect Set-Cookie attributes and blocked-cookie reasons, test strict or default browser cookie handling, check expiry and post-refresh identity, and observe CSRF on a genuine same-stay write. Safari/WebKit, Firefox and a physical QR scan were outside the executed coverage. No backend exception was observed in the tested unauthenticated responses. Provider runtime logs for a failing valid exchange were unavailable because that request has not been executed. [Locked QR evidence](screenshots/live-qa/guest-qr-mobile-locked.png)

During the same audit Render later returned HTML HTTP 502 for both `/health` and `/health/ready`, with `x-render-routing: no-deploy`. Booking availability failed in Chromium with `net::ERR_FAILED` and a CORS console error while Vercel still returned HTTP 200. This reproduced the generic transport banner during an upstream outage. The routing result does not identify why the service had no active route. [Browser evidence](screenshots/live-qa/backend-unavailable-mobile.png) · [Render troubleshooting](https://render.com/docs/troubleshooting-deploys)

On the refinement branch, hosted readiness and public room lookup both returned HTTP 200 at the next inspection. The tenant had no rows in `guest_sessions` at that point. The physical-device screenshot shows a rejected credential. The available records cannot establish whether that exact code was used, mistyped, or from an earlier dataset. No code values or hashes were collected.

The candidate reproduced a separate failure in isolated PostgreSQL by forcing response cookie preparation to raise. Regression coverage now verifies that the credential remains usable when that response preparation fails. In a real local Next.js, FastAPI and PostgreSQL run, Chromium iPhone emulation at 320 px with browser storage disabled accepted a fresh code and preserved the HttpOnly session after refresh. Wrong-origin and missing-CSRF requests returned 403, the wrong room and a replayed code returned 401, and locking the session returned 204 followed by 401. This candidate has not been deployed or tested on a physical device. [Isolated browser evidence](screenshots/live-qa/guest-portal-refinement-isolated.png)

ZXing decoded 12 of 12 rendered SVGs generated from the hosted room inventory. Each payload matched the corresponding public HTTPS room URL. The new print card excludes the staff panel's code and passed fixture checks for print layout, clipboard copy, download and reissue. The Render runtime setting and a physical device scan remain live release checks.

### Critical authenticated real-time integration — BLOCKED

Requires valid Guest, Kitchen, Manager and Housekeeping contexts and approval to create an order and a service request. No authenticated WebSocket handshake or post-commit event propagation was observed in this audit. To complete it, observe the kitchen and housekeeping queues before the guest submits the actions. Record sanitized socket handshake status, event type, and guest and manager UI transitions without refreshing. REST success alone cannot satisfy this scenario.

### Booking-to-checkout and group room lifecycle — BLOCKED

Public search and checkout review were reachable. No new reservation was confirmed. The hosted journey requires booking creation, reception check-in, credential exchange, guest services, fulfillment, invoice and `manual_demo` settlement, followed by checkout and revocation. For the group, check in the first room and confirm the sibling remains eligible and unchanged, then check in the sibling independently. Use demo settlement for this journey.

### Owner metrics and QStash

Read-only database inspection found 40 tenant feedback records, with 1 in the last 7 days and 13 in the last 30 days. It found 50 service requests and 50 staff tasks, with 13 of each in the last 7 days and 19 in the last 30 days. The owner-facing visibility issue remains open pending login and a comparison of the rendered selection with the corresponding API window.

QStash records showed real HTTP 200 delivery for all four expected schedules on December 18 UTC. Two low-stock deliveries in the same hotel-local day matched four continuously eligible items, each with one alert. Tenant notifications also had 52 non-null deduplication keys and 52 distinct keys. The reviewed provider sample contained no delivery retries. [Provider delivery-log reference](https://upstash.com/docs/qstash/api-reference/logs/list-logs)

## Prioritized bug register

### QA-001 — High — Public assistant forgets an in-progress booking

- **Role and page.** Public customer on [booking](https://stay-os-eight.vercel.app/booking/banyan-courtyard-demo), with `POST /api/v1/public/banyan-courtyard-demo/assistant/messages`.
- **Reproduction.** Enter “I need accommodation for four guests from December 23 to December 25, 2026.” Then “I prefer one room with one extra bed.” Then provide the synthetic lead guest and contact from the test fixture. End with “Book option 1.” Stay in the same chat and leave the final confirmation control untouched.
- **Expected.** Carry forward dates, party size, preference and lead guest. Resolve the selected option in the latest applicable recommendation set, revalidate inventory and price, and show an explicit confirmation card.
- **Actual.** First HTTP 200 returned available options. Each of the following HTTP 200 responses returned `needs_clarification` and no pending actions. Network inspection confirmed the browser sent the same conversation ID. The real API reproduced the behavior independently. [Masked screenshot](screenshots/live-qa/assistant-context-loss.png)
- **Confirmed cause.** The request includes the latest message and the conversation ID. The backend reads the ID for pending confirmations and trace storage, but the planner receives the current message alone. It receives neither prior turns nor a structured booking draft or previous option set. [Assistant service](../backend/app/agents/service.py) · [Booking frontend](../frontend/app/booking/%5Bslug%5D/page.tsx)
- **Impact.** Customers can search and get a quote, then cannot reliably transition from a multi-turn selection to confirmation. Date, party-size and preference edits lose unchanged inputs.
- **Fix and regression.** Persist only the tenant-scoped structured draft and its applicable option selection, invalidate the quote on edits, reprice through the existing availability service, and keep explicit confirmation. Test the four turns, each edit, cross-conversation isolation, changed availability and price, and zero reservation writes before confirmation. Repeat a real Groq smoke.

### QA-002 — Medium — Public availability offers rooms for a past arrival

- **Role and page.** Public customer on [booking](https://stay-os-eight.vercel.app/booking/banyan-courtyard-demo).
- **Reproduction.** On December 18 hotel-local time, enter December 17–18 for two guests and click Search rooms. Compare with December 30–29, the reversed-date case.
- **Expected.** Past arrival and checkout before arrival are rejected. No booking review should be offered for either invalid range.
- **Actual.** The live availability endpoint returned HTTP 200 and four rooms for the past range. Mobile showed prices and a confirmation control. The reversed range was blocked by native input validation and the direct API returned HTTP 400 `invalid_dates`. No attempt was made to confirm an invalid booking. [Mobile reproduction](screenshots/live-qa/past-availability-mobile.png)
- **Confirmed cause.** The public availability path validates interval order and maximum duration without comparing the arrival with the property's local date. The booking options path performs that comparison. The public check-in input has no minimum date. [Availability service](../backend/app/modules/reservations/service.py) · [Recovery options](../backend/app/modules/reservations/booking_options.py)
- **Impact.** Users can review an invalid itinerary and get inconsistent results across reservation entry points.
- **Fix and regression.** Apply one hotel-local arrival guard at the public search and booking boundaries. Prevent past input in the form and retain same-day arrivals. Cover both public search routes, direct booking requests and AI preparation, including hotel-local midnight, cross-year checkout and reversed dates.

## Sanitized evidence

- [Mobile homepage](screenshots/live-qa/homepage-mobile.png)
- [Mobile group checkout review](screenshots/live-qa/booking-group-review-mobile.png)
- [Mobile split itinerary](screenshots/live-qa/split-stay-mobile.png)
- [Past-date booking reproduction](screenshots/live-qa/past-availability-mobile.png)
- [Public AI conversation with contact bubble masked](screenshots/live-qa/assistant-context-loss.png)
- [Locked mobile QR route](screenshots/live-qa/guest-qr-mobile-locked.png)

No screenshots were taken while entering passwords or showing access codes. Browser sessions were not exported. No hosted bookings, payments, tasks, orders, seed records or policy changes were made. The real assistant requests produced normal agent audit traces and one unconfirmed preparation action. One deliberately incorrect login produced a normal authentication failure.

## Remediation order and implementation prompt

1. Restore booking context, exact option selection and price revalidation across turns.
2. Enforce the property-local past-arrival rule consistently across public reservation paths.
3. Complete the sign-in, approved synthetic journeys and WebSocket checks before diagnosing any other reported failures.

> Fix QA-001 and QA-002 only. Persist a minimal tenant-scoped booking draft and its applicable recommended options across assistant turns. Resolve a selected option against that state and revalidate availability and price before creating a pending action. Keep explicit confirmation and the existing authorization and idempotency rules. Apply one property-local past-arrival guard across public and AI reservation paths and prevent past arrivals in the booking form. Add focused tests for the reproduced cases. Run a real Groq smoke and a hosted date-validation retest after an authorized deployment. Leave the architecture and the rest of the UI intact.

## December 20 release follow-up

These results supplement the original 113-item audit.

| Workflow | Status | Evidence |
| --- | --- | --- |
| Booking reference and credential confusion | PASS | The candidate explains the booking-reference mistake before sending an exchange request. This identifies what happened when an `STY-` reference was entered. A separate failed attempt using a real code remains unconfirmed. |
| Owner session initialization and expiry recovery | PASS | Playwright fixtures reproduced HTTP 401, refreshed once, and verified the rotated bearer on the owner document list and multipart upload. A revoked refresh returned the user to sign-in. Hosted Supabase verification requires an authenticated role. |
| Indexed policy persistence and citations | PASS | The hosted tenant stored the PDF as ready, version 1, with two pages and two compatible FastEmbed chunks. The public assistant cited page 2. |
| Consistent dining policy | FAIL | The hosted answer cited breakfast openings of both 7:00 AM and 7:30 AM. The operator approved retaining the existing guide's hours. The conflicting PDF remains indexed until its replacement is verified. |
| Signed-in hosted QR and live event delivery | BLOCKED | Requires reception sign-in on the released build and a fresh credential. Isolated browser results are described above. |

The hosted check found seeded reservation `BANYANP-20261217-088` checked in to room 106, with departure on December 21 in the hotel timezone. If it is still active, reception can use it for the QR-only walkthrough. In **Reservations**, search the reference, open **Guest access**, and select **Issue access code**. Download or scan the room QR. On a physical iPhone, open the link in Safari, submit the booking reference once to see the distinction, and then enter the newly issued code. Verify the room and stay, refresh Safari, and check the **Live updates** indicator. Keep the code out of chat and screenshots. For a failure, report the support reference, approximate time, and room number.

### Hosted acceptance on `5f1d9bc`

Both CI jobs, Vercel and Render passed. Readiness showed PostgreSQL, pgvector, btree_gist, and Redis healthy. The Vercel Authorization preflight passed and a foreign origin received HTTP 400. The anonymous guest route returned HTTP 401 with `Cache-Control: no-store`. Four QStash schedules pointed to the expected Render callbacks. The recent provider sample verified outbox and overdue-task callbacks returned HTTP 200. [CI](https://github.com/26rao/stayOS/actions/runs/50588463217) · [Vercel](https://vercel.com/nehas-projects-c2f830a6/stay-os/EGswXANxApX1aNCvY7YcgHAeXCYP) · [Render](https://dashboard.render.com/web/srv-dcgd04i9lscs73cdabpg/deploys/dep-dcjms5dbedkc73bcdnkg)

| Hosted workflow | Status | Evidence |
| --- | --- | --- |
| Booking-reference explanation | PASS | Mobile Chromium saw the explicit instruction. No exchange request was sent. [Screenshot](screenshots/live-qa/guest-booking-reference-release.png) |
| Category counts, price sorting and allocation | PASS | Chromium compared the rendered counts with the public API for December 21–23. Five available rooms appeared as three category cards. Two Standard rooms showed proposed rooms 105 and 106, one guest per room, and ₹14,000 for two nights. [Screenshot](screenshots/live-qa/booking-category-quantity-release.png) |
| Group recommendations, extra beds, flexible dates and split stays | PASS | Hosted Chromium showed the ₹14,000 two-room option and the ₹12,600 one-extra-bed option for December 30–January 1. A two-segment itinerary covered December 20–January 3 with a December 27 transfer. The flexible option preserved all 14 nights. |
| Real assistant memory and confirmation | PASS | Without confirming the four-turn quote, the tool kept the selected Deluxe room, four guests, one extra bed, dates, and ₹12,600 price across turns. For the separately approved one-night demo stay, an explicit confirmation returned `STY-96F373DF` and replay returned that same reference. PostgreSQL showed one confirmed reservation for room 203 at ₹5,500. |
| Reception issuance, QR download and copy, guest authentication, refresh, replay, expiry and revocation | BLOCKED | The deployed guest form and anonymous guard passed. No signed-in reception session was available. The hosted tenant had zero credential rows at the verification snapshot. Previous isolated fixture tests do not establish hosted success. |
| Concierge write, housekeeping and kitchen fulfillment, WebSocket events, settlement and checkout | BLOCKED | No authenticated guest, kitchen, or housekeeping session was available. The confirmed synthetic reservation is ready to begin the signed-in part of the walkthrough. |
| Owner refresh and document authorization | BLOCKED | The candidate fixture tests passed for refresh, revoked-refresh recovery, and the authenticated upload path. Real owner login, upload authorization, and rendered feedback or performance metrics require an owner session. The database contains 40 feedback and 50 service-request records. |
| Policy replacement | BLOCKED | The approved policy keeps breakfast 7:30–10:30 AM and room service 7:00 AM–10:30 PM IST. Upload the [reconciled policy](banyan-courtyard-policy.md) with the exact title `Banyan_Courtyard_Hotel_Policies.pdf` to supersede version 1 through the versioning service. Current citations and the conflicting breakfast answer were verified. Do not upload the unchanged PDF again. |
| Consistent property naming on `5f1d9bc` | FAIL | API-fed views rendered The Banyan Courtyard (Demo), which is the stored hotel name. The follow-up removes that suffix in presentation while retaining the fictional-property disclosure. Local room illustrations loaded in the browser and were retained. The updated name and disclosure passed the targeted browser fixture. |
| Physical iPhone | NOT TESTED | Chromium mobile emulation only. |

**Hosted latency.** Warm QR FAQ requests took 1,117–1,340 ms end to end with zero model and tool calls. The first measured check-in policy request took 13,325 ms, including 11,194 ms in embedding. The warm repeat took 2,471 ms, including 208 ms in embedding. Four real Groq booking turns took 2,007–3,412 ms each. The initial readiness call was 3,669 ms. A Render process cold start was not confirmed.

**Physical walkthrough.** On December 20 hotel-local time, reception can search `STY-96F373DF`, verify room 203 is ready, and select **Check in**. In **Guest access · Room 203**, download the room QR or copy the portal link and copy the separate latest access code. The QR should open `https://stay-os-eight.vercel.app/guest/access?hotel=banyan-courtyard-demo&room=203`. Open it in Safari on the iPhone. Enter the booking reference first to check the explanation, then paste the unused code to open the correct stay. Refresh Safari and check **Live updates**. Stop before using a protected record or forcing check-in if the arrival window has passed. Share support references only for failed attempts. The host had no guest credential records when checked.

**Reset planning.** A read-only `stayos-dev` dry run found 134 reservations, including 120 with the known premium seed marker and 14 outside it. The labeled records link to 80 guests, 90 stays, 106 orders, 50 service requests, 90 invoices, and 40 feedback records. This is an inventory of the candidate batch, rather than an approved deletion list. Preserve `STY-EAD09EA8`, `STY-E2DCD68F`, `STY-96F373DF`, the six named Supabase users, all existing memberships, the property records, and infrastructure. The existing reset helper would delete the hotel and memberships. A recoverable backup, dependency-aware preservation counts, exact recreation counts, isolated rehearsal, and explicit scope approval are pending. The release made one approved confirmed reservation and ordinary assistant audit traces. No reset, guest request, food order, or payment was performed.

## December 21 room 204 retest

`STY-837DFD47` was already checked in to Deluxe room 204 for December 21–24, two guests and ₹16,500. Read-only inspection confirmed the matching active stay. The hosted button fetched the room QR with HTTP 200, but the inline panel rendered from −613 to −224 px relative to a 785 px viewport. Both Supabase password grants and authenticated profiles returned 200 during reproduction. An earlier reported password-grant 400 was not linked to the off-screen panel.

| Check | Result |
| --- | --- |
| Room QR and copy controls | Hosted QR HTTP 200, SVG download and both clipboard checks passed. ZXing decoded `https://stay-os-eight.vercel.app/guest/access?hotel=banyan-courtyard-demo&room=204`. |
| Fresh issuance and exchange | Reception HTTP 201, first exchange HTTP 200 in mobile Chromium emulation, correct reservation/stay/room, and HTTP 200 after refresh. The Secure SameSite=Lax session cookie was HttpOnly. |
| Negative credential cases | Replaced unused, consumed, expired, wrong-room and wrong-hotel exchanges returned 401. Anonymous profile returned 401. |
| Authenticated WebSocket | Room 204 received a successful HTTP 101 handshake. Event delivery requires a separate business action. |
| Owner refresh and knowledge | Real refresh grant and profile HTTP 200. Active v3 was verified. Hybrid retrieval cited contradictory dining hours, and a combined extra-bed-and-price query abstained. |
| Physical iPhone | Not tested by the assistant. |

The modal regression checks visibility in the viewport after opening and reopening a row, keyboard dismissal, focus restoration and no accidental credential reissue. Printing excludes the access code. The sanitized support reference for the successful exchange is `522b2c35-5c4a-4a55-9a74-26ae5200a849`.

### Deployed drawer and approved completion

| Check | Hosted result |
| --- | --- |
| Actual room 204 drawer | Vercel `4b65b4b` opened a native modal within the 390×844 mobile browser viewport. A direct table fetch had stalled. Playwright forwarded only reservation-list requests to the live API and returned the unchanged 200 responses. QR generation, issuance, exchange and billing used the actual application endpoints. The native table later loaded and showed the checked-out reservation. [Capture without access code](screenshots/live-qa/reception-guest-access-room204.png) |
| First exchange and refresh after deployment | Both returned 200 for the correct room, stay and reservation. The QR-only print article rendered in Chromium print mode. Support reference `a2244f0f-ced1-4273-b255-3ac216ab0c2d`. |
| Concierge and housekeeping | A real assistant tool created one towel request, the housekeeping task was completed, and matching WebSocket frames arrived in the authenticated guest and owner staff contexts. |
| Order and settlement | One ₹140 Cardamom Chai order was delivered through the actual kitchen workflow. Guest and staff sockets received order frames. The ₹16,640 folio was paid once through `manual_demo`. |
| Checkout and revocation | HTTP 200, a turnover task, two guest sessions revoked and HTTP 401 from both clients afterward. PostgreSQL confirmed the stay was checked out with the one payment, delivered order, completed towel request and zero active guest token rows. |
| Policy v4 | The owner upload returned 201 and superseded v3. Queries cited v4 for Deluxe occupancy and cited v4 and the dining guide for consistent breakfast and room-service hours. Eight distinct policy titles remain; this operation only changed one title's active version. |
| Responsive imagery | The three generated 1200×800 WebP room illustrations matched their hosted files. The booking page uses the canonical Banyan name and keeps its fictional-property disclosure. |

Room 204's tested stay is now closed. For an independent iPhone retest, reception must use a currently checked-in synthetic reservation. In **Guest access**, scan or copy the room link, then enter a separately issued, unused code in Safari. Refresh and verify the same room. Keep the code out of screenshots and chat. A physical iPhone was not used during this audit.

The private backup, dependency guard and exact isolated row counts are documented in the [controlled data refresh](controlled-demo-reset.md). The hosted workflow created no extra reservation and made no real payment. The operator later approved the exact selective refresh after the room 105 checks.

Final main commit `b7deaa7` passed both GitHub Actions jobs after two old fixture assertions were aligned with the canonical property name. The full local Playwright suite passed 16 checks. Vercel reported a successful production deployment. Render's unchanged backend returned ready with PostgreSQL, Redis and the required extensions. The approved CORS origin passed and a foreign origin was denied. All four QStash schedules were present, with HTTP 200 recorded in the recent sample for outbox, overdue tasks and low-stock delivery. [Final CI](https://github.com/26rao/stayOS/actions/runs/50815355444) · [Vercel](https://vercel.com/nehas-projects-c2f830a6/stay-os/5PDzBHnzVAVhVMqpwB79L5L7Jx46)

## Final stabilization · room 105 kitchen queue

The reported room 105 order was the 108th result in the kitchen API's oldest-first order. The actual authenticated kitchen API returned HTTP 200 for the unscoped first page, the second page, and the server-side Placed filter. The first page did not contain the order. The other two did. The dashboard only requested the first unscoped page, then applied Placed locally, with zero incoming tickets. The tenant/stay joins, three order items, stock movements, and processed outbox event were verified read-only before any authorized mutation.

The fix reads a complete paginated active snapshot and separately requests recent closed orders. It does not use queued WebSocket payloads as the source of order details. A failed fetch is distinguishable from a successful empty snapshot.

### Kitchen stabilization retest · December 21

| Workflow | Status | Hosted evidence |
| --- | --- | --- |
| Active kitchen queue and authenticated state changes | PASS | The original ₹1,090 ticket appeared in the Placed lane. The deployed active-order API returned HTTP 200. The kitchen account advanced all four transitions. |
| Guest order synchronization and reconnect | PASS | Guest and kitchen connections returned WebSocket HTTP 101. The guest recovered the missed Preparing status after reconnect and received Ready and Delivered without refresh. Two guest and three staff order transition frames were observed after Accepted. |
| Fresh guest access and refresh | PASS | Reception issued through its actual role-scoped API, with HTTP 201. Mobile Chromium exchanged the fresh code once, HTTP 200, and matched the room 105 stay after refresh. QR decode, download and clipboard controls were previously verified on room 204. |
| Guest repair and maintenance completion | PASS | Actual Groq tool execution persisted one request and matching task. The maintenance role completed it. The guest auto-refetched the completion after receiving a task event. Room readiness stayed unchanged until checkout. |
| Itemized billing and checkout | PASS | The invoice had a ₹10,500 room-night line and one ₹1,090 delivered-order line. `manual_demo` settled ₹11,590. Normal checkout returned HTTP 200, revoked three guest sessions, and set the room to dirty. The verified guest profile returned HTTP 401 and the turnover task was present. |
| Physical iPhone and group room-by-room checkout | NOT TESTED | The guest retest used Chromium mobile emulation. No new group was confirmed to exercise both room checkouts. |

[Live kitchen queue](screenshots/stabilization/kitchen.jpg) · [Live guest order](screenshots/stabilization/guest-order.jpg) · [Room QR panel](screenshots/stabilization/reception-qr.png) · [GitHub Actions](https://github.com/26rao/stayOS/actions/runs/50820928685)

The December 21 retest reproduced QA-002. The hosted availability API returned HTTP 200 and offered three rooms for a past arrival. A reversed date range returned HTTP 400. The release candidate uses the same hotel-local date validation for availability, options, single booking, and group checkout. Replays can return an already committed booking. The booking form applies the property-local date minimum and requires departure at least one day later. The matrix records the most recent hosted result.

The approved selective refresh preserved the room 105 workflow, replaced 119 seed reservations with 120, and retained the other 18. An independent read-only check matched every expected fixture count and found zero overlaps, stock violations, order total mismatches, or recreated invoice and payment mismatches. [Scope, counts and restore evidence](controlled-demo-reset.md)
