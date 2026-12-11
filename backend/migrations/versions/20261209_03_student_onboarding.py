"""Add department-wise student onboarding submissions and records.

Revision ID: 20261209_03
Revises: 20261209_02
Create Date: 2026-12-09

The migration is additive: it leaves existing users, departments, batches, and
student associations untouched, and does not generate accounts or seed rows.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261209_03"
down_revision = "20261209_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("students", sa.Column("register_number", sa.String(length=80), nullable=True))
    op.create_index(
        "uq_students_register_number_normalized",
        "students",
        [sa.text("lower(trim(register_number))")],
        unique=True,
        postgresql_where=sa.text("register_number IS NOT NULL"),
    )

    op.create_table(
        "student_onboarding_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("coordinator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("academic_batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supersedes_submission_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("valid_rows", sa.Integer(), nullable=False),
        sa.Column("invalid_rows", sa.Integer(), nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'submitted', 'under_review', 'changes_requested', 'approved', 'rejected')",
            name="ck_student_onboarding_submissions_status",
        ),
        sa.CheckConstraint("total_rows >= 0 AND valid_rows >= 0 AND invalid_rows >= 0 AND duplicate_rows >= 0",
                           name="ck_student_onboarding_submissions_nonnegative_counts"),
        sa.CheckConstraint("total_rows = valid_rows + invalid_rows + duplicate_rows",
                           name="ck_student_onboarding_submissions_count_total"),
        sa.ForeignKeyConstraint(["coordinator_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["academic_batch_id"], ["academic_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supersedes_submission_id"], ["student_onboarding_submissions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_student_onboarding_submissions_coordinator_id", "student_onboarding_submissions", ["coordinator_id"])
    op.create_index("ix_student_onboarding_submissions_department_id", "student_onboarding_submissions", ["department_id"])
    op.create_index("ix_student_onboarding_submissions_academic_batch_id", "student_onboarding_submissions", ["academic_batch_id"])
    op.create_index("ix_student_onboarding_submissions_status", "student_onboarding_submissions", ["status"])

    op.create_table(
        "student_onboarding_rows",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("email_raw", sa.Text(), nullable=True),
        sa.Column("email_normalized", sa.String(length=254), nullable=True),
        sa.Column("register_number_raw", sa.Text(), nullable=True),
        sa.Column("register_number_normalized", sa.String(length=80), nullable=True),
        sa.Column("student_name", sa.Text(), nullable=True),
        sa.Column("validation_status", sa.String(length=16), nullable=False),
        sa.Column("validation_errors", sa.JSON(), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("row_number >= 2", name="ck_student_onboarding_rows_source_row"),
        sa.CheckConstraint("validation_status IN ('valid', 'invalid', 'duplicate')",
                           name="ck_student_onboarding_rows_validation_status"),
        sa.ForeignKeyConstraint(["submission_id"], ["student_onboarding_submissions.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("submission_id", "row_number", name="uq_student_onboarding_submission_row"),
    )
    op.create_index("ix_student_onboarding_rows_email_normalized", "student_onboarding_rows", ["email_normalized"])
    op.create_index("ix_student_onboarding_rows_register_normalized", "student_onboarding_rows", ["register_number_normalized"])
    op.create_index(
        "uq_student_onboarding_approved_email", "student_onboarding_rows", ["email_normalized"], unique=True,
        postgresql_where=sa.text("is_approved IS TRUE"),
    )
    op.create_index(
        "uq_student_onboarding_approved_register_number", "student_onboarding_rows", ["register_number_normalized"], unique=True,
        postgresql_where=sa.text("is_approved IS TRUE AND register_number_normalized IS NOT NULL"),
    )


def downgrade() -> None:
    connection = op.get_bind()
    has_submission_rows = connection.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM student_onboarding_rows)")
    ).scalar()
    has_submissions = connection.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM student_onboarding_submissions)")
    ).scalar()
    has_register_numbers = connection.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM students WHERE register_number IS NOT NULL)")
    ).scalar()
    if has_submission_rows or has_submissions or has_register_numbers:
        raise RuntimeError("Refusing to downgrade Module 3: onboarding or register-number data exists.")
    op.drop_index("uq_student_onboarding_approved_register_number", table_name="student_onboarding_rows")
    op.drop_index("uq_student_onboarding_approved_email", table_name="student_onboarding_rows")
    op.drop_index("ix_student_onboarding_rows_register_normalized", table_name="student_onboarding_rows")
    op.drop_index("ix_student_onboarding_rows_email_normalized", table_name="student_onboarding_rows")
    op.drop_table("student_onboarding_rows")
    op.drop_index("ix_student_onboarding_submissions_status", table_name="student_onboarding_submissions")
    op.drop_index("ix_student_onboarding_submissions_academic_batch_id", table_name="student_onboarding_submissions")
    op.drop_index("ix_student_onboarding_submissions_department_id", table_name="student_onboarding_submissions")
    op.drop_index("ix_student_onboarding_submissions_coordinator_id", table_name="student_onboarding_submissions")
    op.drop_table("student_onboarding_submissions")
    op.drop_index("uq_students_register_number_normalized", table_name="students")
    op.drop_column("students", "register_number")
