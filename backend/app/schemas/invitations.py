from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class InvitationEligibleStudent(BaseModel):
    onboarding_row_id: UUID
    invitation_id: UUID | None
    user_id: UUID | None
    email: str
    register_number: str | None
    student_name: str | None
    department_id: UUID
    department_name: str
    batch_id: UUID
    batch_name: str
    status: str
    attempt_count: int
    last_attempt_at: datetime | None
    activated_at: datetime | None
    last_error_code: str | None
    eligible: bool


class InvitationIssueRequest(BaseModel):
    onboarding_row_ids: list[UUID] = Field(min_length=1, max_length=100)

    @field_validator("onboarding_row_ids")
    @classmethod
    def unique_row_ids(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Do not include the same onboarding record more than once")
        return value


class InvitationResult(BaseModel):
    onboarding_row_id: UUID | None
    invitation_id: UUID | None
    email: str | None
    status: str
    detail: str | None = None


class InvitationAttemptResponse(BaseModel):
    id: UUID
    outcome: str
    error_code: str | None
    credential_regenerated: bool
    created_at: datetime


class InvitationHistoryResponse(BaseModel):
    invitation_id: UUID
    onboarding_row_id: UUID
    user_id: UUID
    status: str
    attempt_count: int
    created_at: datetime
    last_attempt_at: datetime | None
    accepted_at: datetime | None
    activated_at: datetime | None
    last_error_code: str | None
    attempts: list[InvitationAttemptResponse]


class InvitationRetryRequest(BaseModel):
    regenerate_password: bool = False
