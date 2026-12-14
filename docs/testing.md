# Verification strategy

Phase 2 verification: the student and desktop builds completed; Python modules compiled; the users migration and auth role checks passed. Module 2 verification on 2026-12-09: nine `unittest` checks passed, including batch validation/edit/status/archive, duplicate prevention, department counts, student association/retention, coordinator scoping, administrator role guards, and persistence after reopening a file-backed SQLite database. The PostgreSQL Module 2 migration was applied at revision `20261209_02`; the existing three user rows remained, and no academic demo data was inserted. A PostgreSQL transaction-backed create/associate/count/scope/archive workflow passed and was rolled back. API health returned HTTP 200, admin read-only academic lists returned HTTP 200, coordinator access to admin routes and an unassigned department returned HTTP 403, and both Vite roots returned HTTP 200. The desktop production build passed.

Module 3 verification: nine onboarding-focused `unittest` checks cover `.xlsx` validation, row-level and database duplicates, formulas and malformed headers, role guards, coordinator department/batch enforcement, cross-submission conflicts, repeated approval, persistence, transaction rollback, and the invariant that approval creates neither users nor student associations. The additive migration `20261209_03` was applied to the development PostgreSQL database after confirming revision `20261209_02`; existing counts (3 users, 4 departments, 1 batch, 1 coordinator assignment, 0 student associations) remained unchanged, and both new tables contain zero rows. The live API health check returned HTTP 200, OpenAPI listed coordinator/admin onboarding routes, and both route groups returned HTTP 401 without credentials. Desktop production build passed.

Module 4 verification: nine invitation-focused tests cover approved-only issuance, bulk issue, duplicate idempotency, preserved existing accounts, Argon2 verification, correct student role and academic associations, forced password change, safe preview status, SMTP failure/retry with the same temporary password, explicit password regeneration, history, restart persistence, and administrator role checks. At the start of Module 4 work, PostgreSQL was already at `20261210_04` with empty invitation tables and zero case-insensitive user email collisions. Additive migration `20261210_05` renamed the provider-acceptance timestamp while preserving its value and added a defaulted audit flag for explicit password regeneration. A synthetic message was accepted by local Mailpit as `previewed`, verified in its inbox, then removed; no real student email was sent. Real SMTP delivery remains unverified until a real service is configured.

Module 5 verification: six profile-focused tests cover the draft-to-submit workflow, coordinator correction request, student resubmission, independent profile/academic approvals, department isolation, role guards, backend range/reason validation, and persistence. The full backend suite passed 33 tests; student web and desktop Vite production builds passed. Alembic generated offline SQL for the new revision `20261211_06` from base `20261210_05`. Applying the migration and checking the live schema could not be verified in this environment: Docker CLI was unavailable, and the configured PostgreSQL endpoint at `localhost:5433` timed out. No live database records were changed.

PostgreSQL is published on host port 5433 because the host-side connection to 5432 failed authentication. The existing Docker volume was retained.

For a fresh setup, run the additive migration from `backend` after PostgreSQL is reachable:

```powershell
python -m alembic upgrade head
python -m app.seed
```

Then verify admin/coordinator logins in Electron, student login in the web client, first-login password change, role-specific navigation, and that each role receives `403` for the other role's protected dashboard endpoint.

Future domain tests should cover:

- Authentication, password change, role enforcement, and department/batch isolation.
- Excel parsing, email validation, duplicate classification, and invitation state transitions.
- Profile submission and coordinator verification actions.
- Deterministic eligibility boundaries and quota/duplicate candidate consolidation.
- PDF/OCR fallback labeling, identity match priority, and retention of ambiguous/unmatched shortlist rows.
- QR expiry, inactive sessions, duplicate attendance, and manual fallback.

Recommended local checks: start PostgreSQL, run Alembic migrations, seed development-only fictional data, then exercise the three role workflows through the clients and API docs. Never use real student data in the demo database.
