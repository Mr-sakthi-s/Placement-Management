"""Add resume shortlisting data and academic placement fields.

Revision ID: 20261215_07
Revises: 20261211_06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261215_07"
down_revision = "20261211_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("student_academic_records", sa.Column("tenth_percent", sa.Numeric(5, 2)))
    op.add_column("student_academic_records", sa.Column("twelfth_percent", sa.Numeric(5, 2)))
    op.add_column("student_academic_records", sa.Column("diploma_percent", sa.Numeric(5, 2)))
    op.add_column(
        "student_academic_records",
        sa.Column("is_placed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("student_academic_records", sa.Column("placed_company", sa.String(length=160)))
    op.create_check_constraint(
        "ck_student_academic_records_tenth_percent",
        "student_academic_records",
        "tenth_percent IS NULL OR (tenth_percent >= 0 AND tenth_percent <= 100)",
    )
    op.create_check_constraint(
        "ck_student_academic_records_twelfth_percent",
        "student_academic_records",
        "twelfth_percent IS NULL OR (twelfth_percent >= 0 AND twelfth_percent <= 100)",
    )
    op.create_check_constraint(
        "ck_student_academic_records_diploma_percent",
        "student_academic_records",
        "diploma_percent IS NULL OR (diploma_percent >= 0 AND diploma_percent <= 100)",
    )

    op.create_table(
        "student_resumes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_path", sa.String(length=500), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text()),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("file_size_bytes >= 0", name="ck_student_resumes_file_size_bytes"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("student_id", name="uq_student_resumes_student_id"),
    )

    op.create_table(
        "shortlist_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("company_name", sa.String(length=160), nullable=False),
        sa.Column("role_title", sa.String(length=160), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("criteria", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("total_evaluated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("eligible_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("shortlisted_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('email', 'pdf', 'excel', 'manual')",
            name="ck_shortlist_runs_source_type",
        ),
        sa.CheckConstraint(
            "total_evaluated >= 0 AND eligible_count >= 0 AND shortlisted_count >= 0",
            name="ck_shortlist_runs_nonnegative_counts",
        ),
        sa.CheckConstraint("eligible_count <= total_evaluated", name="ck_shortlist_runs_eligible_count"),
        sa.CheckConstraint("shortlisted_count <= eligible_count", name="ck_shortlist_runs_shortlisted_count"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shortlist_runs_created_by", "shortlist_runs", ["created_by"])
    op.create_index("ix_shortlist_runs_source_type", "shortlist_runs", ["source_type"])

    op.create_table(
        "shortlist_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("eligible", sa.Boolean(), nullable=False),
        sa.Column("ineligible_reasons", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("priority_rank", sa.Integer()),
        sa.Column("match_score", sa.Numeric(5, 2)),
        sa.Column("matched_skills", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("missing_skills", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("score_breakdown", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("has_resume", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.CheckConstraint(
            "decision IN ('shortlisted', 'waitlisted', 'rejected')",
            name="ck_shortlist_results_decision",
        ),
        sa.CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 100)",
            name="ck_shortlist_results_match_score",
        ),
        sa.CheckConstraint("priority_rank IS NULL OR priority_rank >= 1", name="ck_shortlist_results_priority_rank"),
        sa.ForeignKeyConstraint(["run_id"], ["shortlist_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "student_id", name="uq_shortlist_results_run_student"),
    )
    op.create_index("ix_shortlist_results_run_id", "shortlist_results", ["run_id"])
    op.create_index("ix_shortlist_results_student_id", "shortlist_results", ["student_id"])


def downgrade() -> None:
    connection = op.get_bind()
    for table in ("shortlist_results", "shortlist_runs", "student_resumes"):
        if connection.execute(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table}")')).scalar():
            raise RuntimeError(f"Refusing to downgrade: {table} contains resume shortlisting data.")

    for index_name in ("ix_shortlist_results_student_id", "ix_shortlist_results_run_id"):
        op.drop_index(index_name, table_name="shortlist_results")
    op.drop_table("shortlist_results")
    for index_name in ("ix_shortlist_runs_source_type", "ix_shortlist_runs_created_by"):
        op.drop_index(index_name, table_name="shortlist_runs")
    op.drop_table("shortlist_runs")
    op.drop_table("student_resumes")

    op.drop_constraint("ck_student_academic_records_diploma_percent", "student_academic_records", type_="check")
    op.drop_constraint("ck_student_academic_records_twelfth_percent", "student_academic_records", type_="check")
    op.drop_constraint("ck_student_academic_records_tenth_percent", "student_academic_records", type_="check")
    op.drop_column("student_academic_records", "placed_company")
    op.drop_column("student_academic_records", "is_placed")
    op.drop_column("student_academic_records", "diploma_percent")
    op.drop_column("student_academic_records", "twelfth_percent")
    op.drop_column("student_academic_records", "tenth_percent")
