from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


SourceType = Literal["email", "pdf", "excel", "manual"]
ShortlistDecision = Literal["shortlisted", "waitlisted", "rejected"]


class StudentResumeCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    original_filename: str = Field(min_length=1, max_length=255)
    stored_path: str = Field(min_length=1, max_length=500)
    file_size_bytes: int = Field(ge=0)
    extracted_text: str | None = None


class StudentResumeResponse(BaseModel):
    id: UUID
    student_id: UUID
    original_filename: str
    stored_path: str
    file_size_bytes: int
    extracted_text: str | None
    uploaded_at: datetime


class ShortlistRunCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=1, max_length=160)
    company_name: str = Field(min_length=1, max_length=160)
    role_title: str = Field(min_length=1, max_length=160)
    source_type: SourceType
    criteria: dict = Field(default_factory=dict)
    total_evaluated: int = Field(default=0, ge=0)
    eligible_count: int = Field(default=0, ge=0)
    shortlisted_count: int = Field(default=0, ge=0)


class ShortlistCriteriaInput(BaseModel):
    model_config = {"extra": "forbid"}
    jd_text: str = Field(default="", max_length=100000)
    required_skills: list[str] = Field(default_factory=list, max_length=100)
    min_tenth_percent: Decimal | None = Field(default=None, ge=0, le=100)
    min_twelfth_percent: Decimal | None = Field(default=None, ge=0, le=100)
    min_diploma_percent: Decimal | None = Field(default=None, ge=0, le=100)
    min_ug_cgpa: Decimal | None = Field(default=None, ge=0, le=10)
    max_active_backlogs: int | None = Field(default=None, ge=0)
    max_total_backlogs: int | None = Field(default=None, ge=0)
    allowed_departments: list[str] = Field(default_factory=list, max_length=100)
    allowed_batches: list[str] = Field(default_factory=list, max_length=100)
    target_batch_year: int | None = Field(default=None, ge=2000, le=2200)
    verified_only: bool = False
    unplaced_only: bool = False
    allowed_placed_companies: list[str] = Field(default_factory=list, max_length=100)


class ShortlistExecutionRequest(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=1, max_length=160)
    company_name: str = Field(min_length=1, max_length=160)
    role_title: str = Field(min_length=1, max_length=160)
    source_type: SourceType = "manual"
    criteria: ShortlistCriteriaInput = Field(default_factory=ShortlistCriteriaInput)
    candidate_emails: list[str] = Field(default_factory=list, max_length=10000)
    candidate_register_numbers: list[str] = Field(default_factory=list, max_length=10000)

    @field_validator("title", "company_name", "role_title")
    @classmethod
    def trim_required_text(cls, value: str):
        value = value.strip()
        if not value:
            raise ValueError("This field must not be blank")
        return value


class ShortlistDecisionUpdateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    decision: ShortlistDecision


class ShortlistResultCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    student_id: UUID
    eligible: bool
    ineligible_reasons: list[str] = Field(default_factory=list)
    priority_rank: int | None = Field(default=None, ge=1)
    match_score: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    score_breakdown: dict = Field(default_factory=dict)
    decision: ShortlistDecision
    has_resume: bool = False


class ShortlistResultResponse(ShortlistResultCreateRequest):
    id: UUID
    run_id: UUID
    full_name: str | None = None
    email: str | None = None
    register_number: str | None = None
    department_name: str | None = None
    batch_name: str | None = None
    phone: str | None = None
    tenth_percent: Decimal | None = None
    twelfth_percent: Decimal | None = None
    diploma_percent: Decimal | None = None
    cgpa: Decimal | None = None
    active_backlogs: int | None = None
    total_backlogs: int | None = None
    is_placed: bool | None = None
    placed_company: str | None = None


class ShortlistRunResponse(BaseModel):
    id: UUID
    title: str
    company_name: str
    role_title: str
    created_by: UUID
    source_type: SourceType
    criteria: dict
    total_evaluated: int
    eligible_count: int
    shortlisted_count: int
    created_at: datetime
    results: list[ShortlistResultResponse] = Field(default_factory=list)
