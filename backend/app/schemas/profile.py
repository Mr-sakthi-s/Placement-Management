from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

VerificationStatus = Literal["not_submitted", "pending_review", "correction_requested", "approved", "rejected"]
ReviewSection = Literal["profile", "academic"]
ReviewAction = Literal["approved", "rejected", "correction_requested"]


def _clean(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    result = value.strip()
    if len(result) > limit:
        raise ValueError(f"Text must be {limit} characters or fewer")
    return result or None


class SemesterResultInput(BaseModel):
    semester_number: int = Field(ge=1, le=12)
    gpa: Decimal | None = Field(default=None, ge=0, le=10, max_digits=4, decimal_places=2)
    active_backlogs: int = Field(default=0, ge=0, le=100)
    total_backlogs: int = Field(default=0, ge=0, le=100)

    @model_validator(mode="after")
    def valid_backlogs(self):
        if self.active_backlogs > self.total_backlogs:
            raise ValueError("Active backlogs cannot exceed total backlogs")
        return self


class ProfileDraftRequest(BaseModel):
    model_config = {"extra": "forbid"}
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    skills: str | None = Field(default=None, max_length=4000)
    programming_languages: str | None = Field(default=None, max_length=2000)
    certifications: str | None = Field(default=None, max_length=4000)
    projects: str | None = Field(default=None, max_length=8000)
    internships: str | None = Field(default=None, max_length=8000)
    cgpa: Decimal | None = Field(default=None, ge=0, le=10, max_digits=4, decimal_places=2)
    tenth_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    twelfth_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    diploma_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    active_backlogs: int = Field(default=0, ge=0, le=100)
    total_backlogs: int = Field(default=0, ge=0, le=100)
    semester_results: list[SemesterResultInput] = Field(default_factory=list, max_length=12)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None):
        value = _clean(value, 32)
        if value is not None:
            digits = sum(ch.isdigit() for ch in value)
            if digits < 7 or any(not (ch.isdigit() or ch in "+()- .") for ch in value):
                raise ValueError("Enter a valid phone number")
        return value

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None):
        value = _clean(value, 160)
        if value is not None and len(value) < 2:
            raise ValueError("Enter a valid full name")
        return value

    @field_validator("skills", "programming_languages", "certifications", "projects", "internships")
    @classmethod
    def normalize_text(cls, value: str | None, info):
        return _clean(value, info.field_name and {
            "skills": 4000, "programming_languages": 2000, "certifications": 4000,
            "projects": 8000, "internships": 8000,
        }[info.field_name])

    @model_validator(mode="after")
    def validate_results(self):
        if self.active_backlogs > self.total_backlogs:
            raise ValueError("Active backlogs cannot exceed total backlogs")
        semester_numbers = [result.semester_number for result in self.semester_results]
        if len(semester_numbers) != len(set(semester_numbers)):
            raise ValueError("Each semester can be entered only once")
        return self


class VerificationActionResponse(BaseModel):
    id: UUID
    section: ReviewSection
    action: Literal["submitted", "resubmitted", "approved", "rejected", "correction_requested"]
    actor_id: UUID
    actor_name: str
    reason: str | None
    created_at: datetime


class StudentProfileResponse(BaseModel):
    student_id: UUID
    full_name: str
    email: str
    register_number: str | None
    department_id: UUID
    department_name: str
    academic_batch_id: UUID
    academic_batch_name: str
    phone: str | None
    skills: str | None
    programming_languages: str | None
    certifications: str | None
    projects: str | None
    internships: str | None
    profile_status: VerificationStatus
    academic_status: VerificationStatus
    profile_completion_percent: int
    profile_correction_reason: str | None
    academic_correction_reason: str | None
    cgpa: Decimal | None
    tenth_percent: Decimal | None
    twelfth_percent: Decimal | None
    diploma_percent: Decimal | None
    is_placed: bool
    placed_company: str | None
    active_backlogs: int
    total_backlogs: int
    semester_results: list[SemesterResultInput]
    history: list[VerificationActionResponse]


class VerificationListItem(BaseModel):
    student_id: UUID
    full_name: str
    email: str
    register_number: str | None
    department_name: str
    academic_batch_name: str
    profile_status: VerificationStatus
    academic_status: VerificationStatus
    profile_completion_percent: int
    submitted_at: datetime | None


class ReviewActionRequest(BaseModel):
    section: ReviewSection
    action: ReviewAction
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None):
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def require_explanation(self):
        if self.action in {"rejected", "correction_requested"} and not self.reason:
            raise ValueError("A reason is required when rejecting or requesting corrections")
        return self
