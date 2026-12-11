from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.database.session import get_db
from app.models.academic import AcademicBatch, Department
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.onboarding.service import cross_submission_conflicts, registered_conflicts
from app.schemas.onboarding import (
    ApprovedOnboardingRecord, OnboardingConflictResponse, OnboardingReviewRequest,
    OnboardingRowResponse, OnboardingSubmissionDetail, OnboardingSubmissionResponse,
)

router = APIRouter(prefix="/api/v1/admin/onboarding", tags=["student onboarding - admin"])
ADMIN = Depends(require_roles("administrator"))
STATUSES = {"draft", "submitted", "under_review", "changes_requested", "approved", "rejected"}


def _base(db: Session, submission: StudentOnboardingSubmission) -> OnboardingSubmissionResponse:
    department = db.get(Department, submission.department_id)
    batch = db.get(AcademicBatch, submission.academic_batch_id)
    coordinator = db.get(User, submission.coordinator_id)
    return OnboardingSubmissionResponse(
        id=submission.id, coordinator_id=submission.coordinator_id,
        coordinator_name=coordinator.full_name, coordinator_email=coordinator.email,
        department_id=submission.department_id, department_name=department.name,
        academic_batch_id=submission.academic_batch_id, batch_name=batch.name,
        supersedes_submission_id=submission.supersedes_submission_id,
        original_filename=submission.original_filename, file_size_bytes=submission.file_size_bytes,
        status=submission.status, total_rows=submission.total_rows, valid_rows=submission.valid_rows,
        invalid_rows=submission.invalid_rows, duplicate_rows=submission.duplicate_rows,
        review_reason=submission.review_reason, created_at=submission.created_at,
        submitted_at=submission.submitted_at, reviewed_at=submission.reviewed_at,
    )


def _detail(db: Session, submission: StudentOnboardingSubmission) -> OnboardingSubmissionDetail:
    rows = list(db.scalars(select(StudentOnboardingRow).where(
        StudentOnboardingRow.submission_id == submission.id
    ).order_by(StudentOnboardingRow.row_number)))
    conflicts = [OnboardingConflictResponse(
        submission_id=other.id, row_number=row.row_number, email=row.email_raw,
        register_number=row.register_number_raw, department_id=department.id,
        department_name=department.name, batch_id=batch.id, batch_name=batch.name,
        submission_status=other.status, conflict_types=types,
    ) for other, row, department, batch, types in cross_submission_conflicts(db, submission)]
    database_conflicts = registered_conflicts(db, rows)
    effective_status = {
        row.id: "duplicate" if database_conflicts.get(row.id) and row.validation_status == "valid"
        else row.validation_status
        for row in rows
    }
    payload = _base(db, submission).model_dump()
    payload["valid_rows"] = sum(value == "valid" for value in effective_status.values())
    payload["invalid_rows"] = sum(value == "invalid" for value in effective_status.values())
    payload["duplicate_rows"] = sum(value == "duplicate" for value in effective_status.values())
    detail_rows = []
    for row in rows:
        errors = list(row.validation_errors or [])
        known_codes = {item.get("code") for item in errors}
        errors.extend(item for item in database_conflicts.get(row.id, []) if item["code"] not in known_codes)
        detail_rows.append(OnboardingRowResponse(
            id=row.id, row_number=row.row_number, email=row.email_raw,
            register_number=row.register_number_raw, student_name=row.student_name,
            validation_status=effective_status[row.id], validation_errors=errors,
            is_approved=row.is_approved,
        ).model_dump())
    payload["rows"] = detail_rows
    payload["cross_submission_conflicts"] = [item.model_dump() for item in conflicts]
    return OnboardingSubmissionDetail.model_validate(payload)


def _get_submission(db: Session, submission_id: UUID, *, lock: bool = False):
    query = select(StudentOnboardingSubmission).where(StudentOnboardingSubmission.id == submission_id)
    if lock:
        query = query.with_for_update()
    submission = db.scalar(query)
    if submission is None:
        raise HTTPException(status_code=404, detail="Onboarding submission not found")
    return submission


@router.get("/submissions", response_model=list[OnboardingSubmissionResponse], dependencies=[ADMIN])
def list_submissions(status_filter: str | None = Query(default=None, alias="status"),
                     department_id: UUID | None = None, batch_id: UUID | None = None,
                     db: Session = Depends(get_db)):
    if status_filter is not None and status_filter not in STATUSES:
        raise HTTPException(status_code=422, detail="Unknown submission status")
    query = select(StudentOnboardingSubmission).order_by(StudentOnboardingSubmission.created_at.desc()).limit(1000)
    if status_filter:
        query = query.where(StudentOnboardingSubmission.status == status_filter)
    if department_id:
        query = query.where(StudentOnboardingSubmission.department_id == department_id)
    if batch_id:
        query = query.where(StudentOnboardingSubmission.academic_batch_id == batch_id)
    return [_base(db, item) for item in db.scalars(query)]


@router.get("/submissions/{submission_id}", response_model=OnboardingSubmissionDetail, dependencies=[ADMIN])
def get_submission(submission_id: UUID, db: Session = Depends(get_db)):
    return _detail(db, _get_submission(db, submission_id))


@router.post("/submissions/{submission_id}/begin-review", response_model=OnboardingSubmissionDetail, dependencies=[ADMIN])
def begin_review(submission_id: UUID, db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id, lock=True)
    if submission.status != "submitted":
        raise HTTPException(status_code=409, detail="Only submitted records can enter review")
    submission.status = "under_review"
    db.commit()
    db.refresh(submission)
    return _detail(db, submission)


def _review_action(submission_id: UUID, payload: OnboardingReviewRequest, new_status: str, db: Session):
    submission = _get_submission(db, submission_id, lock=True)
    if submission.status not in {"submitted", "under_review"}:
        raise HTTPException(status_code=409, detail="Only submitted or under-review records can be reviewed")
    submission.status = new_status
    submission.review_reason = payload.reason
    submission.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(submission)
    return _detail(db, submission)


@router.post("/submissions/{submission_id}/request-changes", response_model=OnboardingSubmissionDetail, dependencies=[ADMIN])
def request_changes(submission_id: UUID, payload: OnboardingReviewRequest, db: Session = Depends(get_db)):
    return _review_action(submission_id, payload, "changes_requested", db)


@router.post("/submissions/{submission_id}/reject", response_model=OnboardingSubmissionDetail, dependencies=[ADMIN])
def reject_submission(submission_id: UUID, payload: OnboardingReviewRequest, db: Session = Depends(get_db)):
    return _review_action(submission_id, payload, "rejected", db)


@router.post("/submissions/{submission_id}/approve", response_model=OnboardingSubmissionDetail, dependencies=[ADMIN])
def approve_submission(submission_id: UUID, db: Session = Depends(get_db)):
    submission = _get_submission(db, submission_id, lock=True)
    if submission.status not in {"submitted", "under_review"}:
        raise HTTPException(status_code=409, detail="Only submitted or under-review records can be approved")
    rows = list(db.scalars(select(StudentOnboardingRow).where(
        StudentOnboardingRow.submission_id == submission.id
    ).with_for_update()))
    if not rows:
        raise HTTPException(status_code=409, detail="Submission has no student rows")
    if any(row.validation_status != "valid" for row in rows):
        raise HTTPException(status_code=409, detail="Correct or remove every invalid or duplicate row before approval")
    if registered_conflicts(db, rows):
        raise HTTPException(status_code=409, detail="One or more rows now conflict with registered accounts or students")
    if cross_submission_conflicts(db, submission):
        raise HTTPException(status_code=409, detail="One or more rows conflict with another submitted, reviewed, or approved file")
    now = datetime.now(timezone.utc)
    for row in rows:
        row.is_approved = True
        row.approved_at = now
    submission.status = "approved"
    submission.review_reason = None
    submission.reviewed_at = now
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Another submission was approved with a matching email or register number") from exc
    db.refresh(submission)
    return _detail(db, submission)


@router.get("/consolidated", response_model=list[ApprovedOnboardingRecord], dependencies=[ADMIN])
def consolidated_records(department_id: UUID | None = None, batch_id: UUID | None = None,
                         db: Session = Depends(get_db)):
    query = (select(StudentOnboardingRow, StudentOnboardingSubmission, Department, AcademicBatch)
             .join(StudentOnboardingSubmission, StudentOnboardingSubmission.id == StudentOnboardingRow.submission_id)
             .join(Department, Department.id == StudentOnboardingSubmission.department_id)
             .join(AcademicBatch, AcademicBatch.id == StudentOnboardingSubmission.academic_batch_id)
             .where(StudentOnboardingRow.is_approved.is_(True))
             .order_by(Department.name.asc(), AcademicBatch.start_year.desc(), StudentOnboardingRow.row_number.asc())
             .limit(10000))
    if department_id:
        query = query.where(StudentOnboardingSubmission.department_id == department_id)
    if batch_id:
        query = query.where(StudentOnboardingSubmission.academic_batch_id == batch_id)
    return [ApprovedOnboardingRecord(
        id=row.id, submission_id=submission.id, email=row.email_normalized,
        register_number=row.register_number_raw, student_name=row.student_name,
        department_id=department.id, department_name=department.name,
        batch_id=batch.id, batch_name=batch.name, coordinator_id=submission.coordinator_id,
        approved_at=row.approved_at,
    ) for row, submission, department, batch in db.execute(query)]
