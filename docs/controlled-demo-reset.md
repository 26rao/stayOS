# Controlled Banyan demo reset proposal

**Completed December 21, 2026.** After room 105 passed hosted checkout and session revocation, the approved refresh committed the exact row counts below in one tenant-scoped transaction. It replaced 119 fixture reservations with 120 and retained the other 18, including room 105.

## Tenant and preservation rules

Target the Supabase DEV project `puqpqecwayuisgrltpur`, hotel slug `banyan-courtyard-demo`, and the deterministic `BANYANP-20261217` seed batch. The rehearsal matched fixture UUIDs derived from the tenant ID and the original seed prefix. It left non-batch reservations and their descendants intact. It also excluded seed reservation `BANYANP-20261217-089` because a payment outside the seed references its invoice. The shared fixture guest is reused in the new batch.

Preserve all 18 reservations outside the proposed deletion, including `STY-EAD09EA8`, `STY-E2DCD68F`, `STY-96F373DF`, `STY-837DFD47`, and the room 105 reproduction `STY-D7388D93`. Preserve their stays, charges, feedback, staff actions, inventory movements, audit history and credentials. Preserve all six named Supabase users, all 11 property memberships, 12 rooms, room types and rates, catalogue and stock, all knowledge versions, PostgreSQL extensions, Redis, and the four QStash schedules.

| Tenant fixture records | Delete | Recreate |
| --- | ---: | ---: |
| Guests | 79 | 79 |
| Reservations | 119 | 120 |
| Stays | 89 | 90 |
| Orders | 105 | 106 |
| Order items | 105 | 106 |
| Service requests | 48 | 50 |
| Staff tasks | 48 | 50 |
| Invoices | 89 | 90 |
| Invoice lines | 181 | 182 |
| Payments | 84 | 84 |
| Feedback | 40 | 40 |
| Seed notifications | 30 | 30 |

The final rehearsal and hosted transaction started at 137 reservations and produced 138 after replacement. Both verified retained records across 29 tables, the five explicitly protected references, all 11 memberships, and the reservation linked to an outside-batch payment. The hosted result had six active stays and one ready arrival on the hotel-local date. There were zero overlapping live reservations, conflicting active stays, negative stock entries, and recreated invoice total mismatches.

The independent read-only check found 97 guests, 93 stays, 24 menu items, 30 stock items, 109 orders, 55 service requests, 58 tasks, 93 invoices, 87 payments, 40 feedback records, 92 notifications, and eight active knowledge documents. It matched all 120 canonical reservation IDs and the full fixture manifest. No stay chronology, order total, fixture invoice, or captured-payment mismatch was found. Alembic remains at `0015`.

## Backup and execution gate

- The fresh pre-change backup `stayos-dev-banyan-20261221T143743Z.dump` is in the operator's private StayOS backup directory. It has 29 public table data sections covering the affected operational records. The reset candidates had zero guest credential records. The archive restored into a scratch schema in the separate TEST database, where the exact refresh was rehearsed. The archive stays private.
- Verified SHA-256 is `0bc906c90bf809f65be032076aed4566cc5f990d76c4be193a60fc78fff3011b`.
- Before a hosted apply, refresh and restore-test the backup if the tenant has changed. Recalculate the exact deletion manifest and reject extra dependencies or tally drift. Anchor the fixture schedule to the hotel's `Asia/Kolkata` date, avoid preserved reservations and unavailable rooms, and report any capacity shortfall before writing.
- Obtain fresh approval if counts or preservation scope change. Perform the tenant-scoped replacement in one transaction and verify preserved fingerprints, protected references, invoice totals and booking exclusion constraints. The legacy hotel-wide reset helper deletes memberships and cannot be used for this plan.
