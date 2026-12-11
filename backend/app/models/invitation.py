import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class StudentInvitation(Base):
    __tablename__ = "student_invitations"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sent', 'previewed', 'failed')",
                        name="ck_student_invitations_status"),
        CheckConstraint("attempt_count >= 0", name="ck_student_invitations_attempt_count"),
        UniqueConstraint("onboarding_row_id", name="uq_student_invitations_onboarding_row"),
        UniqueConstraint("user_id", name="uq_student_invitations_user"),
        Index("ix_student_invitations_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    onboarding_row_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("student_onboarding_rows.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    credential_ciphertext: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class StudentInvitationAttempt(Base):
    __tablename__ = "student_invitation_attempts"
    __table_args__ = (
        CheckConstraint("outcome IN ('sent', 'previewed', 'failed')",
                        name="ck_student_invitation_attempts_outcome"),
        Index("ix_student_invitation_attempts_invitation_created",
              "invitation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invitation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("student_invitations.id", ondelete="RESTRICT"), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    credential_regenerated: Mapped[bool] = mapped_column(Boolean, default=False,
                                                         server_default=text("false"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
