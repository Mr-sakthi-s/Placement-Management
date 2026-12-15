import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class StudentProfile(Base):
    __tablename__ = "student_profiles"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('not_submitted', 'pending_review', 'correction_requested', 'approved', 'rejected')",
            name="ck_student_profiles_verification_status",
        ),
        Index("ix_student_profiles_verification_status", "verification_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    skills: Mapped[str | None] = mapped_column(Text, nullable=True)
    programming_languages: Mapped[str | None] = mapped_column(Text, nullable=True)
    certifications: Mapped[str | None] = mapped_column(Text, nullable=True)
    projects: Mapped[str | None] = mapped_column(Text, nullable=True)
    internships: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="not_submitted", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StudentAcademicRecord(Base):
    __tablename__ = "student_academic_records"
    __table_args__ = (
        CheckConstraint("cgpa IS NULL OR (cgpa >= 0 AND cgpa <= 10)", name="ck_student_academic_records_cgpa"),
        CheckConstraint("tenth_percent IS NULL OR (tenth_percent >= 0 AND tenth_percent <= 100)", name="ck_student_academic_records_tenth_percent"),
        CheckConstraint("twelfth_percent IS NULL OR (twelfth_percent >= 0 AND twelfth_percent <= 100)", name="ck_student_academic_records_twelfth_percent"),
        CheckConstraint("diploma_percent IS NULL OR (diploma_percent >= 0 AND diploma_percent <= 100)", name="ck_student_academic_records_diploma_percent"),
        CheckConstraint("active_backlogs >= 0 AND total_backlogs >= 0", name="ck_student_academic_records_backlogs"),
        CheckConstraint("active_backlogs <= total_backlogs", name="ck_student_academic_records_active_backlogs"),
        CheckConstraint(
            "verification_status IN ('not_submitted', 'pending_review', 'correction_requested', 'approved', 'rejected')",
            name="ck_student_academic_records_verification_status",
        ),
        Index("ix_student_academic_records_verification_status", "verification_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    cgpa: Mapped[float | None] = mapped_column(Numeric(4, 2), nullable=True)
    tenth_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    twelfth_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    diploma_percent: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    is_placed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    placed_company: Mapped[str | None] = mapped_column(String(160), nullable=True)
    active_backlogs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_backlogs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="not_submitted", nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StudentSemesterResult(Base):
    __tablename__ = "student_semester_results"
    __table_args__ = (
        CheckConstraint("semester_number BETWEEN 1 AND 12", name="ck_student_semester_results_number"),
        CheckConstraint("gpa IS NULL OR (gpa >= 0 AND gpa <= 10)", name="ck_student_semester_results_gpa"),
        CheckConstraint("active_backlogs >= 0 AND total_backlogs >= 0", name="ck_student_semester_results_backlogs"),
        CheckConstraint("active_backlogs <= total_backlogs", name="ck_student_semester_results_active_backlogs"),
        UniqueConstraint("student_id", "semester_number", name="uq_student_semester_results_student_semester"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    semester_number: Mapped[int] = mapped_column(Integer, nullable=False)
    gpa: Mapped[float | None] = mapped_column(Numeric(4, 2), nullable=True)
    active_backlogs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_backlogs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ProfileVerificationAction(Base):
    __tablename__ = "profile_verification_actions"
    __table_args__ = (
        CheckConstraint("section IN ('profile', 'academic')", name="ck_profile_verification_actions_section"),
        CheckConstraint(
            "action IN ('submitted', 'resubmitted', 'approved', 'rejected', 'correction_requested')",
            name="ck_profile_verification_actions_action",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    section: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
