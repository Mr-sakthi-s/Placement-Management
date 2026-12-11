"""Add academic batches, departments, coordinator assignments, and student associations.

Revision ID: 20261209_02
Revises: 20261206_01
Create Date: 2026-12-09

This migration is additive. It does not seed rows, modify users, or delete existing data.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261209_02"
down_revision = "20261206_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_departments_name_lower", "departments", [sa.text("lower(name)")], unique=True)
    op.create_index("uq_departments_code_lower", "departments", [sa.text("lower(code)")], unique=True)

    op.create_table(
        "academic_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("start_year", sa.Integer(), nullable=False),
        sa.Column("end_year", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("start_year < end_year", name="ck_academic_batches_year_range"),
        sa.CheckConstraint("status IN ('active', 'inactive', 'archived')", name="ck_academic_batches_status"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("start_year", "end_year", name="uq_academic_batches_year_range"),
    )
    op.create_index("uq_academic_batches_name_lower", "academic_batches", [sa.text("lower(name)")], unique=True)

    op.create_table(
        "coordinator_department_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("coordinator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["coordinator_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("coordinator_id", "department_id", name="uq_coordinator_department_assignment"),
    )
    op.create_index("ix_coordinator_department_assignments_coordinator_id", "coordinator_department_assignments", ["coordinator_id"])
    op.create_index("ix_coordinator_department_assignments_department_id", "coordinator_department_assignments", ["department_id"])

    op.create_table(
        "students",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("academic_batch_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('active', 'inactive', 'archived')", name="ck_students_status"),
        sa.ForeignKeyConstraint(["academic_batch_id"], ["academic_batches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_students_user_id"),
    )
    op.create_index("ix_students_academic_batch_id", "students", ["academic_batch_id"])
    op.create_index("ix_students_department_id", "students", ["department_id"])


def downgrade() -> None:
    connection = op.get_bind()
    for table_name in ("students", "coordinator_department_assignments", "academic_batches", "departments"):
        if connection.execute(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table_name}")')).scalar():
            raise RuntimeError(
                f"Refusing to downgrade: {table_name} contains data. Export or migrate those records first."
            )
    op.drop_index("ix_students_department_id", table_name="students")
    op.drop_index("ix_students_academic_batch_id", table_name="students")
    op.drop_table("students")
    op.drop_index("ix_coordinator_department_assignments_department_id", table_name="coordinator_department_assignments")
    op.drop_index("ix_coordinator_department_assignments_coordinator_id", table_name="coordinator_department_assignments")
    op.drop_table("coordinator_department_assignments")
    op.drop_index("uq_academic_batches_name_lower", table_name="academic_batches")
    op.drop_table("academic_batches")
    op.drop_index("uq_departments_code_lower", table_name="departments")
    op.drop_index("uq_departments_name_lower", table_name="departments")
    op.drop_table("departments")
