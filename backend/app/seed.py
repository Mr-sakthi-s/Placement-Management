"""Create development-only fictional accounts for the three application roles."""

from sqlalchemy import select

from app.auth.security import hash_password
from app.database.session import SessionLocal
from app.models.user import User

DEMO_ACCOUNTS = [
    ("admin@placement.dev", "Placement Administrator", "administrator", "AdminDemo!2026", False),
    ("coordinator@placement.dev", "Demo Department Coordinator", "coordinator", "CoordDemo!2026", False),
    ("student@placement.dev", "Demo Student", "student", "StudentDemo!2026", True),
]


def main() -> None:
    with SessionLocal() as db:
        created = 0
        created_accounts = []
        existing_accounts = []
        for email, name, role, password, must_change in DEMO_ACCOUNTS:
            exists = db.scalar(select(User.id).where(User.email == email))
            if exists:
                existing_accounts.append(email)
                continue
            db.add(User(email=email, full_name=name, role=role, password_hash=hash_password(password),
                        is_active=True, must_change_password=must_change))
            created += 1
            created_accounts.append((role, email, password, must_change))
        db.commit()
    print(f"Created {created} development demo accounts (existing accounts were left unchanged).")
    for role, email, password, must_change in created_accounts:
        first_login = " (password change required at first login)" if must_change else ""
        print(f"{role.title()}: {email} / {password}{first_login}")
    for email in existing_accounts:
        print(f"Existing account left unchanged: {email}; password not displayed.")


if __name__ == "__main__":
    main()
