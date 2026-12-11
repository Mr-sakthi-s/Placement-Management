from datetime import datetime, timezone
from pathlib import PurePath
import re
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.core.config import settings
from app.database.session import get_db
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.onboarding.excel import parse_workbook, template_workbook
from app.onboarding.service import create_row_models, validation_counts
from app.schemas.onboarding import (
    OnboardingBatchOption, OnboardingDepartmentOption, OnboardingRowResponse, OnboardingSubmissionDetail,
    OnboardingSubmissionResponse,
)

router = APIRouter(prefix="/api/v1/coordinator/onboarding", tags=["student onboarding - coordinator"])
COORDINATOR = Depends(require_roles("coordinator"))


def _submission_response(db: Session, submission: StudentOnboardingSubmission) -> OnboardingSubmissionResponse:
    department = db.get(Department, submission.department_id)
    batch = db.get(AcademicBatch, submission.academic_batch_id)
    coordinator = db.get(User, submission.coordinator_id)
    return OnboardingSubmissionResponse(
        id=submission.id,
        coordinator_id=submission.coordinator_id,
        coordinator_name=coordinator.full_name,
        coordinator_email=coordinator.email,
        department_id=submission.department_id,
        department_name=department.name,
        academic_batch_id=submission.academic_batch_id,
        batch_name=batch.name,
        supersedes_submission_id=submission.supersedes_submission_id,
        original_filename=submission.original_filename,
        file_size_bytes=submission.file_size_bytes,
        status=submission.status,
        total_rows=submission.total_rows,
        valid_rows=submission.valid_rows,
        invalid_rows=submission.invalid_rows,
        duplicate_rows=submission.duplicate_rows,
        review_reason=submission.review_reason,
        created_at=submission.created_at,
        submitted_at=submission.submitted_at,
        reviewed_at=submission.reviewed_at,
    )


def _submission_detail(db: Session, submission: StudentOnboardingSubmission) -> OnboardingSubmissionDetail:
    rows = list(db.scalars(select(StudentOnboardingRow).where(
        StudentOnboardingRow.submission_id == submission.id
    ).order_by(StudentOnboardingRow.row_number.asc())))
    base = _submission_response(db, submission).model_dump()
    base["rows"] = [OnboardingRowResponse(
        id=row.id,
        row_number=row.row_number,
        email=row.email_raw,
        register_number=row.register_number_raw,
        student_name=row.student_name,
        validation_status=row.validation_status,
        validation_errors=row.validation_errors,
        is_approved=row.is_approved,
    ) for row in rows]
    base["cross_submission_conflicts"] = []
    return OnboardingSubmissionDetail.model_validate(base)


def _safe_filename(filename: str | None) -> str:
    basename = PurePath((filename or "student_onboarding.xlsx").replace("\\", "/")).name
    basename = re.sub(r"[\r\n\x00]", "_", basename).strip()
    if not basename or len(basename) > 255:
        raise HTTPException(status_code=422, detail="The original filename must be 1–255 characters")
    return basename


def _active_department_ids(db: Session, coordinator_id: UUID) -> list[UUID]:
    return list(db.scalars(
        select(CoordinatorDepartmentAssignment.department_id)
        .join(Department, Department.id == CoordinatorDepartmentAssignment.department_id)
        .where(
            CoordinatorDepartmentAssignment.coordinator_id == coordinator_id,
            CoordinatorDepartmentAssignment.is_active.is_(True),
            Department.is_active.is_(True),
        )
    ))


@router.get("/academic-batches", response_model=list[OnboardingBatchOption], dependencies=[COORDINATOR])
def list_active_batches(db: Session = Depends(get_db)):
    batches = db.scalars(select(AcademicBatch).where(AcademicBatch.status == "active")
                         .order_by(AcademicBatch.start_year.desc(), AcademicBatch.name.asc()))
    return [OnboardingBatchOption(id=batch.id, name=batch.name,
                                  start_year=batch.start_year, end_year=batch.end_year) for batch in batches]


@router.get("/department-scope", response_model=list[OnboardingDepartmentOption])
def list_assigned_departments(user: User = Depends(require_roles("coordinator")), db: Session = Depends(get_db)):
    query = (select(Department).join(CoordinatorDepartmentAssignment,
             CoordinatorDepartmentAssignment.department_id == Department.id)
             .where(CoordinatorDepartmentAssignment.coordinator_id == user.id,
                    CoordinatorDepartmentAssignment.is_active.is_(True), Department.is_active.is_(True))
             .order_by(Department.name.asc()))
    return [OnboardingDepartmentOption(id=item.id, name=item.name, code=item.code) for item in db.scalars(query)]


@router.get("/template.xlsx", dependencies=[COORDINATOR])
def download_template():
    content = template_workbook()
    return StreamingResponse(
        iter([content]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="student_onboarding_template.xlsx"'},
    )


@router.post("/submissions", response_model=OnboardingSubmissionDetail, status_code=status.HTTP_201_CREATED,
             dependencies=[COORDINATOR])
async def upload_submission(
    file: UploadFile = File(...),
    academic_batch_id: UUID = Form(...),
    supersedes_submission_id: UUID | None = Form(default=None),
    user: User = Depends(require_roles("coordinator")),
    db: Session = Depends(get_db),
):
    max_bytes = settings.max_upload_mb * 1024 * 1024
    content = await file.read(max_bytes + 1)
    await file.close()
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Workbook exceeds the {settings.max_upload_mb} MB upload limit")
    filename = _safe_filename(file.filename)
    parsed_rows = parse_workbook(content, filename, db)

    assigned_department_ids = _active_department_ids(db, user.id)
    if len(assigned_department_ids) != 1:
        raise HTTPException(status_code=409, detail="Onboarding requires exactly one active department assignment. Ask an administrator to review your department access.")
    department_id = assigned_department_ids[0]

    batch = db.get(AcademicBatch, academic_batch_id)
    if batch is None or batch.status != "active":
        raise HTTPException(status_code=422, detail="Select an existing active academic batch")

    if supersedes_submission_id is not None:
        previous = db.get(StudentOnboardingSubmission, supersedes_submission_id)
        if (previous is None or previous.coordinator_id != user.id
                or previous.department_id != department_id
                or previous.academic_batch_id != academic_batch_id
                or previous.status != "changes_requested"):
            raise HTTPException(status_code=409, detail="A correction must reference your changes-requested submission for the same department and batch")

    counts = validation_counts(parsed_rows)
    submission = StudentOnboardingSubmission(
        coordinator_id=user.id,
        department_id=department_id,
        academic_batch_id=academic_batch_id,
        supersedes_submission_id=supersedes_submission_id,
        original_filename=filename,
        file_size_bytes=len(content),
        status="draft",
        **counts,
    )
    db.add(submission)
    try:
        db.flush()
        db.add_all(create_row_models(submission.id, parsed_rows))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not store this onboarding preview because a referenced record is no longer available") from exc
    db.refresh(submission)
    return _submission_detail(db, submission)


@router.get("/submissions", response_model=list[OnboardingSubmissionResponse], dependencies=[COORDINATOR])
def list_my_submissions(
    submission_status: str | None = Query(default=None, alias="status"),
    user: User = Depends(require_roles("coordinator")),
    db: Session = Depends(get_db),
):
    valid_statuses = {"draft", "submitted", "under_review", "changes_requested", "approved", "rejected"}
    if submission_status is not None and submission_status not in valid_statuses:
        raise HTTPException(status_code=422, detail="Unknown submission status")
    query = select(StudentOnboardingSubmission).where(StudentOnboardingSubmission.coordinator_id == user.id)
    if submission_status:
        query = query.where(StudentOnboardingSubmission.status == submission_status)
    query = query.order_by(StudentOnboardingSubmission.created_at.desc()).limit(500)
    return [_submission_response(db, item) for item in db.scalars(query)]


@router.get("/submissions/{submission_id}", response_model=OnboardingSubmissionDetail, dependencies=[COORDINATOR])
def get_my_submission(submission_id: UUID, user: User = Depends(require_roles("coordinator")),
                      db: Session = Depends(get_db)):
    submission = db.get(StudentOnboardingSubmission, submission_id)
    if submission is None or submission.coordinator_id != user.id:
        raise HTTPException(status_code=404, detail="Submission not found")
    return _submission_detail(db, submission)


@router.post("/submissions/{submission_id}/submit", response_model=OnboardingSubmissionDetail,
             dependencies=[COORDINATOR])
def submit_for_review(submission_id: UUID, user: User = Depends(require_roles("coordinator")),
                      db: Session = Depends(get_db)):
    submission = db.scalar(select(StudentOnboardingSubmission).where(
        StudentOnboardingSubmission.id == submission_id,
        StudentOnboardingSubmission.coordinator_id == user.id,
    ).with_for_update())
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    if submission.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft submissions can be submitted; submitted rows are immutable")
    rows = list(db.scalars(select(StudentOnboardingRow).where(
        StudentOnboardingRow.submission_id == submission.id
    )))
    if not rows or any(row.validation_status != "valid" for row in rows):
        raise HTTPException(status_code=409, detail="Every row must be valid before the submission can be sent for review")
    if submission.department_id not in _active_department_ids(db, user.id):
        raise HTTPException(status_code=403, detail="Your department assignment is no longer active")
    submission.status = "submitted"
    submission.submitted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(submission)
    return _submission_detail(db, submission)
