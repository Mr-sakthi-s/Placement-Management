from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


def clean_required_text(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("This field cannot be blank")
    return value


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=32)

    @field_validator("name", "code")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return clean_required_text(value)

    @field_validator("code")
    @classmethod
    def uppercase_code(cls, value: str) -> str:
        return value.upper()


class DepartmentPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    code: str | None = Field(default=None, min_length=1, max_length=32)

    @field_validator("name", "code")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("This field cannot be null")
        return clean_required_text(value)

    @field_validator("code")
    @classmethod
    def uppercase_optional_code(cls, value: str | None) -> str | None:
        return value.upper()


class DepartmentResponse(BaseModel):
    id: UUID
    name: str
    code: str
    is_active: bool
    student_count: int
    created_at: datetime
    updated_at: datetime


class AcademicBatchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    start_year: int = Field(ge=1900, le=2200)
    end_year: int = Field(ge=1901, le=2201)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        return clean_required_text(value)

    @model_validator(mode="after")
    def validate_year_range(self):
        if self.start_year >= self.end_year:
            raise ValueError("end_year must be later than start_year")
        return self


class AcademicBatchPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    start_year: int | None = Field(default=None, ge=1900, le=2200)
    end_year: int | None = Field(default=None, ge=1901, le=2201)

    @field_validator("name")
    @classmethod
    def trim_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("name cannot be null")
        return clean_required_text(value)

    @field_validator("start_year", "end_year")
    @classmethod
    def reject_null_year(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("Year values cannot be null")
        return value

    @model_validator(mode="after")
    def validate_year_range(self):
        if self.start_year is not None and self.end_year is not None and self.start_year >= self.end_year:
            raise ValueError("end_year must be later than start_year")
        return self


class AcademicBatchResponse(BaseModel):
    id: UUID
    name: str
    start_year: int
    end_year: int
    status: str
    student_count: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class StudentAssociationCreate(BaseModel):
    user_id: UUID
    academic_batch_id: UUID
    department_id: UUID


class StudentAssociationPatch(BaseModel):
    academic_batch_id: UUID | None = None
    department_id: UUID | None = None

    @field_validator("academic_batch_id", "department_id")
    @classmethod
    def reject_null_association(cls, value: UUID | None) -> UUID:
        if value is None:
            raise ValueError("Student associations cannot be null")
        return value


class StudentResponse(BaseModel):
    id: UUID
    user_id: UUID
    email: str
    full_name: str
    academic_batch_id: UUID
    batch_name: str
    department_id: UUID
    department_name: str
    department_code: str
    status: str
    created_at: datetime
    updated_at: datetime


class StudentStatusRequest(BaseModel):
    status: str = Field(pattern="^(active|inactive|archived)$")


class CoordinatorAssignmentRequest(BaseModel):
    coordinator_id: UUID


class CoordinatorAssignmentResponse(BaseModel):
    coordinator_id: UUID
    email: str
    full_name: str
    department_id: UUID
    department_name: str
    is_active: bool
    created_at: datetime


class StudentAccountResponse(BaseModel):
    id: UUID
    email: str
    full_name: str
    assigned: bool


class CoordinatorAccountResponse(BaseModel):
    id: UUID
    email: str
    full_name: str

