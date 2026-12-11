"""Add student invitations and delivery history.

Revision ID: 20261210_04
Revises: 20261209_03
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261210_04"
down_revision = "20261209_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    duplicates = connection.execute(sa.text(
        "SELECT lower(trim(email)) FROM users GROUP BY lower(trim(email)) HAVING count(*) > 1 LIMIT 1"
    )).first()
    if duplicates:
        raise RuntimeError(
            "Cannot add case-insensitive user email uniqueness: existing users contain a case/whitespace duplicate. "
            "Resolve the account conflict explicitly, then retry the migration."
        )

    op.create_index("uq_users_email_normalized", "users", [sa.text("lower(trim(email))")], unique=True)
    op.create_table(
        "student_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("onboarding_row_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("credential_ciphertext", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'sent', 'previewed', 'failed')",
                           name="ck_student_invitations_status"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_student_invitations_attempt_count"),
        sa.ForeignKeyConstraint(["onboarding_row_id"], ["student_onboarding_rows.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("onboarding_row_id", name="uq_student_invitations_onboarding_row"),
        sa.UniqueConstraint("user_id", name="uq_student_invitations_user"),
    )
    op.create_index("ix_student_invitations_status", "student_invitations", ["status"])

    op.create_table(
        "student_invitation_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("invitation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("outcome IN ('sent', 'previewed', 'failed')",
                           name="ck_student_invitation_attempts_outcome"),
        sa.ForeignKeyConstraint(["invitation_id"], ["student_invitations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_student_invitation_attempts_invitation_created",
                    "student_invitation_attempts", ["invitation_id", "created_at"])


def downgrade() -> None:
    connection = op.get_bind()
    has_attempts = connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM student_invitation_attempts)"
    )).scalar()
    has_invitations = connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM student_invitations)"
    )).scalar()
    if has_attempts or has_invitations:
        raise RuntimeError("Refusing to downgrade Module 4: invitation records or delivery history exist.")
    op.drop_index("ix_student_invitation_attempts_invitation_created", table_name="student_invitation_attempts")
    op.drop_table("student_invitation_attempts")
    op.drop_index("ix_student_invitations_status", table_name="student_invitations")
    op.drop_table("student_invitations")
    op.drop_index("uq_users_email_normalized", table_name="users")
