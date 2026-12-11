"""Clarify provider acceptance and audit explicit credential regeneration.

Revision ID: 20261210_05
Revises: 20261210_04
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa

revision = "20261210_05"
down_revision = "20261210_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Preserve any existing timestamp values while clarifying that this records
    # SMTP acceptance, not confirmed recipient mailbox delivery.
    op.alter_column("student_invitations", "delivered_at", new_column_name="accepted_at")
    op.add_column(
        "student_invitation_attempts",
        sa.Column("credential_regenerated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    connection = op.get_bind()
    has_attempts = connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM student_invitation_attempts)"
    )).scalar()
    has_invitations = connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM student_invitations)"
    )).scalar()
    if has_attempts or has_invitations:
        raise RuntimeError("Refusing to downgrade invitation audit fields while invitation history exists.")
    op.drop_column("student_invitation_attempts", "credential_regenerated")
    op.alter_column("student_invitations", "accepted_at", new_column_name="delivered_at")
