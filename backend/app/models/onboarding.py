import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String,
    Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class StudentOnboardingSubmission(Base):
    __tablename__ = "student_onboarding_submissions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'submitted', 'under_review', 'changes_requested', 'approved', 'rejected')",
            name="ck_student_onboarding_submissions_status",
        ),
        CheckConstraint("total_rows >= 0 AND valid_rows >= 0 AND invalid_rows >= 0 AND duplicate_rows >= 0",
                        name="ck_student_onboarding_submissions_nonnegative_counts"),
        CheckConstraint("total_rows = valid_rows + invalid_rows + duplicate_rows",
                        name="ck_student_onboarding_submissions_count_total"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    coordinator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    academic_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("academic_batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    supersedes_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("student_onboarding_submissions.id", ondelete="RESTRICT"), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalid_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudentOnboardingRow(Base):
    __tablename__ = "student_onboarding_rows"
    __table_args__ = (
        CheckConstraint("row_number >= 2", name="ck_student_onboarding_rows_source_row"),
        CheckConstraint("validation_status IN ('valid', 'invalid', 'duplicate')",
                        name="ck_student_onboarding_rows_validation_status"),
        UniqueConstraint("submission_id", "row_number", name="uq_student_onboarding_submission_row"),
        Index("ix_student_onboarding_rows_email_normalized", "email_normalized"),
        Index("ix_student_onboarding_rows_register_normalized", "register_number_normalized"),
        Index("uq_student_onboarding_approved_email", "email_normalized", unique=True,
              postgresql_where=text("is_approved IS TRUE"), sqlite_where=text("is_approved IS TRUE")),
        Index("uq_student_onboarding_approved_register_number", "register_number_normalized", unique=True,
              postgresql_where=text("is_approved IS TRUE AND register_number_normalized IS NOT NULL"),
              sqlite_where=text("is_approved IS TRUE AND register_number_normalized IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("student_onboarding_submissions.id", ondelete="RESTRICT"), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    email_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_normalized: Mapped[str | None] = mapped_column(String(254), nullable=True)
    register_number_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    register_number_normalized: Mapped[str | None] = mapped_column(String(80), nullable=True)
    student_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_status: Mapped[str] = mapped_column(String(16), nullable=False)
    validation_errors: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

