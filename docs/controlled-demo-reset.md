# Controlled Banyan demo reset proposal

**Approval pending.** The rehearsal restored the verified demo archive into a new schema on the isolated test project. The live `stayos-dev` database was read only for backup and inspection. No hosted reset ran.

## Tenant and preservation rules

Target the Supabase DEV project `puqpqecwayuisgrltpur`, hotel slug `banyan-courtyard-demo`, and the deterministic `BANYANP-20261217` seed batch. The rehearsal matched fixture UUIDs derived from the tenant ID and the original seed prefix. It left non-batch reservations and their descendants intact. It also excluded seed reservation `BANYANP-20261217-089` because a payment outside the seed references its invoice. The shared fixture guest is reused in the new batch.

Preserve all 16 reservations outside the proposed deletion, including `STY-EAD09EA8`, `STY-E2DCD68F`, `STY-96F373DF`, and `STY-837DFD47`. Preserve their stays, charges, feedback, staff actions, inventory movements, audit history and credentials. Preserve all six named Supabase users, all 11 property memberships, 12 rooms, room types and rates, catalogue and stock, all knowledge versions, PostgreSQL extensions, Redis, and the four QStash schedules.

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

The December 21, 2026 hotel-local rehearsal produced 136 reservations after replacement. It compared fingerprints for non-batch records across 29 tables and verified all preserved booking references and memberships. The first isolated attempt exposed the extra payment dependency. The successful attempt preserved the linked reservation and related records.

## Backup and execution gate

- `stayos-dev-banyan-20261221T135109Z.dump` is in the operator's private StayOS backup directory. It was captured after the approved room 204 checkout and v4 policy activation. It contains 29 public table data sections and omits Supabase Auth and guest credential data. The reset candidates had zero guest credential records. The custom archive was readable with `pg_restore`, restored into an isolated scratch schema, and produced the counts above. The archive is neither committed nor published.
- SHA-256 is `c6d76f383f63b280cc922fe31411d8151df96213cfe717323164a1c226948732`.
- Before a hosted apply, refresh and restore-test the backup if the tenant has changed. Recalculate the exact deletion manifest and reject extra dependencies or tally drift. Anchor the fixture schedule to the hotel's `Asia/Kolkata` date, avoid preserved reservations and unavailable rooms, and report any capacity shortfall before writing.
- Request separate approval for the refreshed manifest. Perform the tenant-scoped replacement in one transaction and verify preserved fingerprints, protected references, invoice totals and booking exclusion constraints. The legacy hotel-wide reset helper deletes memberships and cannot be used for this plan.
