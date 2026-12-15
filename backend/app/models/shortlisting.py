import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class StudentResume(Base):
    __tablename__ = "student_resumes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, unique=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ShortlistRun(Base):
    __tablename__ = "shortlist_runs"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('email', 'pdf', 'excel', 'manual')",
            name="ck_shortlist_runs_source_type",
        ),
        CheckConstraint(
            "total_evaluated >= 0 AND eligible_count >= 0 AND shortlisted_count >= 0",
            name="ck_shortlist_runs_nonnegative_counts",
        ),
        CheckConstraint("eligible_count <= total_evaluated", name="ck_shortlist_runs_eligible_count"),
        CheckConstraint("shortlisted_count <= eligible_count", name="ck_shortlist_runs_shortlisted_count"),
        Index("ix_shortlist_runs_created_by", "created_by"),
        Index("ix_shortlist_runs_source_type", "source_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role_title: Mapped[str] = mapped_column(String(160), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    criteria: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    total_evaluated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    eligible_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shortlisted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ShortlistResult(Base):
    __tablename__ = "shortlist_results"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('shortlisted', 'waitlisted', 'rejected')",
            name="ck_shortlist_results_decision",
        ),
        CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 100)",
            name="ck_shortlist_results_match_score",
        ),
        CheckConstraint("priority_rank IS NULL OR priority_rank >= 1", name="ck_shortlist_results_priority_rank"),
        UniqueConstraint("run_id", "student_id", name="uq_shortlist_results_run_student"),
        Index("ix_shortlist_results_run_id", "run_id"),
        Index("ix_shortlist_results_student_id", "student_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("shortlist_runs.id", ondelete="CASCADE"), nullable=False,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False,
    )
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ineligible_reasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    priority_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    match_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    matched_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    missing_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    has_resume: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
