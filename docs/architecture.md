# Architecture

```text
Student React/Vite web ─┐
                        ├── REST/JSON ── FastAPI modular monolith ── SQLAlchemy ── PostgreSQL
Electron + React/Vite ──┘                         │
                                                  ├── Local safe file storage (documents)
                                                  └── Configurable SMTP / local Mailpit preview
```

The Electron app hosts one React client and selects administrator or coordinator navigation from the authenticated role. The backend remains the source of truth for permissions, department/batch scope, validation, eligibility rules, and audit events. Module 2 implements administrator batch and department management, student academic associations, and coordinator department scoping. Module 3 stores immutable Excel onboarding submission versions and normalized rows separately from login users and student associations. Module 4 creates a student account and academic association only when an administrator invites an approved row; delivery attempts are recorded separately. Temporary passwords are Argon2-hashed for login and encrypted in the invitation outbox only until an SMTP server accepts delivery. Local Mailpit messages are labeled previewed and never reported as delivered. Module 5 stores student profile information, academic summaries and semester results, separate profile/academic verification states, and append-only review actions. Student profile APIs derive identity from the authenticated account; coordinator verification reads and writes are limited by active department assignments. The existing authentication guard continues to require a password change before normal role-protected APIs.

## Modules

Authentication remains in `backend/app/auth`. Academic management is organized under `backend/app/academics`, with academic models exported from `backend/app/models`. Student Excel onboarding lives in `backend/app/onboarding`; administrator invitation APIs and SMTP delivery live in `backend/app/invitations`; profile and verification APIs live in `backend/app/profiles`. Other planned modules include companies/drives, candidates/shortlists, attendance, documents, notifications, and analytics. Profile document upload remains part of the later document-storage module.

## Development milestones

1. Foundation: monorepo, app shells, settings, PostgreSQL, API health, migration framework, docs.
2. Authentication and role dashboards: secure login, first-login password change, server-side role checks, separate student and staff navigation.
3. Academic management: departments, academic batches, student associations, coordinator department scope.
4. Student onboarding: immutable `.xlsx` preview versions, validation, correction review, and approval into a consolidated pending-student list.
5. Student invitations: approved-only account creation, forced password change, SMTP delivery, retries, and invitation history.
6. Student profiles and verification tasks.
7. Placement: company/drive management, deterministic eligibility, quota tasks, selections, exports.
8. Documents: PDF/OCR extraction, human-correctable requirements, shortlist matching and review.
9. Attendance: dynamic QR session tokens, duplicate-safe attendance, manual fallback and reporting.
10. Integration: role-scope review, end-to-end workflow checks, setup and known-limitations documentation.
