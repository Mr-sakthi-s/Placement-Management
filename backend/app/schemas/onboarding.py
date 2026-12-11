from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class OnboardingBatchOption(BaseModel):
    id: UUID
    name: str
    start_year: int
    end_year: int


class OnboardingDepartmentOption(BaseModel):
    id: UUID
    name: str
    code: str


class OnboardingRowResponse(BaseModel):
    id: UUID
    row_number: int
    email: str | None
    register_number: str | None
    student_name: str | None
    validation_status: str
    validation_errors: list[dict[str, str]]
    is_approved: bool


class OnboardingConflictResponse(BaseModel):
    submission_id: UUID
    row_number: int
    email: str | None
    register_number: str | None
    department_id: UUID
    department_name: str
    batch_id: UUID
    batch_name: str
    submission_status: str
    conflict_types: list[str]


class OnboardingSubmissionResponse(BaseModel):
    id: UUID
    coordinator_id: UUID
    coordinator_name: str
    coordinator_email: str
    department_id: UUID
    department_name: str
    academic_batch_id: UUID
    batch_name: str
    supersedes_submission_id: UUID | None
    original_filename: str
    file_size_bytes: int
    status: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    review_reason: str | None
    created_at: datetime
    submitted_at: datetime | None
    reviewed_at: datetime | None


class OnboardingSubmissionDetail(OnboardingSubmissionResponse):
    rows: list[OnboardingRowResponse]
    cross_submission_conflicts: list[OnboardingConflictResponse] = Field(default_factory=list)


class OnboardingReviewRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Reason must contain at least 3 non-space characters")
        return value


class ApprovedOnboardingRecord(BaseModel):
    id: UUID
    submission_id: UUID
    email: str
    register_number: str | None
    student_name: str | None
    department_id: UUID
    department_name: str
    batch_id: UUID
    batch_name: str
    coordinator_id: UUID
    approved_at: datetime
