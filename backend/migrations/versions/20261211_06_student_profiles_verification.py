"""Add student profile, semester results, and append-only review history.

Revision ID: 20261211_06
Revises: 20261210_05
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261211_06"
down_revision = "20261210_05"
branch_labels = None
depends_on = None

STATUS_CHECK = "verification_status IN ('not_submitted', 'pending_review', 'correction_requested', 'approved', 'rejected')"


def upgrade() -> None:
    op.create_table(
        "student_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("phone", sa.String(32)),
        sa.Column("skills", sa.Text()),
        sa.Column("programming_languages", sa.Text()),
        sa.Column("certifications", sa.Text()),
        sa.Column("projects", sa.Text()),
        sa.Column("internships", sa.Text()),
        sa.Column("verification_status", sa.String(32), server_default="not_submitted", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(STATUS_CHECK, name="ck_student_profiles_verification_status"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id"),
    )
    op.create_index("ix_student_profiles_verification_status", "student_profiles", ["verification_status"])
    op.create_table(
        "student_academic_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("cgpa", sa.Numeric(4, 2)),
        sa.Column("active_backlogs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_backlogs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("verification_status", sa.String(32), server_default="not_submitted", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("cgpa IS NULL OR (cgpa >= 0 AND cgpa <= 10)", name="ck_student_academic_records_cgpa"),
        sa.CheckConstraint("active_backlogs >= 0 AND total_backlogs >= 0", name="ck_student_academic_records_backlogs"),
        sa.CheckConstraint("active_backlogs <= total_backlogs", name="ck_student_academic_records_active_backlogs"),
        sa.CheckConstraint(STATUS_CHECK, name="ck_student_academic_records_verification_status"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id"),
    )
    op.create_index("ix_student_academic_records_verification_status", "student_academic_records", ["verification_status"])
    op.create_table(
        "student_semester_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("semester_number", sa.Integer(), nullable=False),
        sa.Column("gpa", sa.Numeric(4, 2)),
        sa.Column("active_backlogs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_backlogs", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("semester_number BETWEEN 1 AND 12", name="ck_student_semester_results_number"),
        sa.CheckConstraint("gpa IS NULL OR (gpa >= 0 AND gpa <= 10)", name="ck_student_semester_results_gpa"),
        sa.CheckConstraint("active_backlogs >= 0 AND total_backlogs >= 0", name="ck_student_semester_results_backlogs"),
        sa.CheckConstraint("active_backlogs <= total_backlogs", name="ck_student_semester_results_active_backlogs"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", "semester_number", name="uq_student_semester_results_student_semester"),
    )
    op.create_index("ix_student_semester_results_student_id", "student_semester_results", ["student_id"])
    op.create_table(
        "profile_verification_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("section", sa.String(16), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("section IN ('profile', 'academic')", name="ck_profile_verification_actions_section"),
        sa.CheckConstraint("action IN ('submitted', 'resubmitted', 'approved', 'rejected', 'correction_requested')",
                           name="ck_profile_verification_actions_action"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_profile_verification_actions_student_id", "profile_verification_actions", ["student_id"])


def downgrade() -> None:
    connection = op.get_bind()
    for table in ("profile_verification_actions", "student_semester_results", "student_academic_records", "student_profiles"):
        if connection.execute(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table}")')).scalar():
            raise RuntimeError(f"Refusing to downgrade: {table} contains profile or verification history.")
    op.drop_index("ix_profile_verification_actions_student_id", table_name="profile_verification_actions")
    op.drop_table("profile_verification_actions")
    op.drop_index("ix_student_semester_results_student_id", table_name="student_semester_results")
    op.drop_table("student_semester_results")
    op.drop_index("ix_student_academic_records_verification_status", table_name="student_academic_records")
    op.drop_table("student_academic_records")
    op.drop_index("ix_student_profiles_verification_status", table_name="student_profiles")
    op.drop_table("student_profiles")
