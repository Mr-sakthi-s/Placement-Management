# Intelligent Centralized Placement Coordination and Student Data Management System

A college placement workflow prototype with a student web portal, one role-aware Electron desktop client for placement administrators and department coordinators, and a shared FastAPI backend backed by PostgreSQL.

## Current status

Phase 1 foundation, Phase 2 authentication, Module 2 academic batch/department management, Module 3 student onboarding/consolidation, and Module 4 student invitations are implemented. Module 4 turns only approved onboarding rows into student accounts and academic associations when an administrator initiates an invitation. It uses the existing authentication and forced password-change flow. Student profile, drive, attendance, notification, and other placement workflow APIs remain subsequent work.

## Prerequisites

- Node.js 20+ and npm
- Python 3.11+
- Docker Desktop with Compose

## Run locally

1. Start PostgreSQL: `docker compose up -d db` (published at `localhost:5433`; container port remains 5432)
2. Configure the backend: `if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }` (preserves an existing local environment file)
3. Create a Python environment and install dependencies from `backend/requirements.txt`.
4. From `backend`, start the API: `uvicorn app.main:app --reload --port 8000`. Swagger UI is at `http://localhost:8000/docs`.
5. In `apps/student-web`, run `npm install` then `npm run dev` (port 5173).
6. In `apps/desktop`, run `npm install` then `npm run desktop` (Electron with Vite on port 5174).
7. Run the database migration and development accounts from `backend`: `alembic upgrade head`, then `python -m app.seed`.

The student web app has its own student sign-in at `http://localhost:5173/login`. The desktop app opens a staff role chooser at `http://localhost:5174/login`; administrator and placement coordinator sign-ins are also available directly at `/login/admin` and `/login/coordinator`. Each desktop sign-in accepts only its matching role, and protected routes are checked against the API user role.

After upgrading the database, open **Academic batches** and **Departments** in the administrator desktop workspace. Create institutional records according to college policy; no sample academic data is seeded. Use **Students** to associate existing student accounts with one active department and batch, and **Departments** to assign coordinator accounts. Coordinators see only student associations for their assigned departments. Module 2 and Module 3 migrations are additive and leave existing user rows unchanged. For Module 3, coordinators use **Student onboarding**; administrators use **Onboarding review**. Download the template, remove its marked sample row, upload an `.xlsx`, review the preview, then submit it. Admin approval adds only consolidated onboarding rows; account provisioning and student associations remain separate workflows.

The default Compose profile runs PostgreSQL; the optional `email-preview` profile runs Mailpit bound to localhost. API and clients run locally. The credentials in Compose are development-only. Replace secrets and credentials before any shared or production deployment.

For local invitation previews, generate an encryption key and add it to `backend/.env` as `INVITATION_ENCRYPTION_KEY`:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose --profile email-preview up -d mailpit
```

Mailpit captures preview messages at `http://127.0.0.1:8025`; preview status is explicitly **not delivered**. The backend defaults to `EMAIL_MODE=preview` and only permits a local SMTP capture host in that mode. For real delivery, set `EMAIL_MODE=smtp`, `SMTP_HOST`, `SMTP_PORT`, optional SMTP credentials, `SMTP_TLS_MODE`, `SMTP_FROM_EMAIL`, and `STUDENT_PORTAL_URL` in the backend environment. A `sent` status means the configured SMTP server accepted the message, not that a recipient inbox confirmed delivery. The encryption key must remain stable to retry failed delivery with the same temporary password.

The PostgreSQL container uses a persistent volume and is published at `localhost:5433` to avoid the host-side authentication issue previously observed on port 5432. The existing volume is retained.

## Demo accounts

Run `python -m app.seed` after applying migrations. These are fictional development-only accounts; do not use them outside a local prototype.

| Role | Email | Password |
|---|---|---|
| Placement administrator | `admin@placement.dev` | `AdminDemo!2026` |
| Department coordinator | `coordinator@placement.dev` | `CoordDemo!2026` |
| Student | `student@placement.dev` | `StudentDemo!2026` (change required at first login) |

Authentication, academic, onboarding, and invitation routes are documented in FastAPI Swagger UI. Invitation management is available to administrators in the desktop application. Unimplemented placement workflow records remain unavailable until those modules are implemented.

## Repository map

- `apps/student-web`: student-facing React application.
- `apps/desktop`: shared administrator/coordinator React interface and Electron shell.
- `backend/app`: modular FastAPI application and domain packages.
- `backend/migrations`: Alembic migration environment.
- `docs`: requirements, architecture, database, and testing notes.

## Privacy and workflow constraints

Clients communicate through the API; neither frontend connects directly to PostgreSQL. The platform is designed to work over internet/mobile data and does not rely on campus Wi-Fi. Class advisors are not system users. Academic coordinator department scope is enforced in the backend; later workflow endpoints must apply the same scope checks.


Testing by ganesh