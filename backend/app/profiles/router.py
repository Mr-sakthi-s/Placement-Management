from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.core.config import settings
from app.database.session import get_db
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.profile import (
    ProfileVerificationAction, StudentAcademicRecord, StudentProfile, StudentSemesterResult,
)
from app.models.shortlisting import StudentResume
from app.models.user import User
from app.schemas.profile import (
    ProfileDraftRequest, ReviewActionRequest, StudentProfileResponse, VerificationActionResponse,
    VerificationListItem,
)
from app.schemas.shortlisting import StudentResumeResponse
from app.shortlisting.resume_extractor import extract_pdf_text, save_resume_pdf

student_router = APIRouter(prefix="/api/v1/student/profile", tags=["student profile"])
coordinator_router = APIRouter(prefix="/api/v1/coordinator/verifications", tags=["profile verification"])
admin_router = APIRouter(prefix="/api/v1/admin/verifications", tags=["profile verification - admin"])


def _ensure_records(db: Session, student: Student) -> tuple[StudentProfile, StudentAcademicRecord]:
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == student.id))
    academic = db.scalar(select(StudentAcademicRecord).where(StudentAcademicRecord.student_id == student.id))
    if profile is None:
        profile = StudentProfile(student_id=student.id)
        db.add(profile)
    if academic is None:
        academic = StudentAcademicRecord(student_id=student.id)
        db.add(academic)
    db.flush()
    return profile, academic


def _student_context(db: Session, user: User):
    row = db.execute(
        select(Student, User, Department, AcademicBatch)
        .join(User, User.id == Student.user_id)
        .join(Department, Department.id == Student.department_id)
        .join(AcademicBatch, AcademicBatch.id == Student.academic_batch_id)
        .where(Student.user_id == user.id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="No academic student record is associated with this account")
    return row


def _history(db: Session, student_id: UUID):
    rows = db.execute(
        select(ProfileVerificationAction, User.full_name)
        .join(User, User.id == ProfileVerificationAction.actor_id)
        .where(ProfileVerificationAction.student_id == student_id)
        .order_by(ProfileVerificationAction.created_at.desc(), ProfileVerificationAction.id.desc())
    )
    return [VerificationActionResponse(
        id=action.id, section=action.section, action=action.action, actor_id=action.actor_id,
        actor_name=actor_name, reason=action.reason, created_at=action.created_at,
    ) for action, actor_name in rows]


def _profile_response(db: Session, row, profile=None, academic=None) -> StudentProfileResponse:
    student, user, department, batch = row
    if profile is None or academic is None:
        profile, academic = _ensure_records(db, student)
        db.commit()
        db.refresh(profile)
        db.refresh(academic)
    semesters = list(db.scalars(
        select(StudentSemesterResult).where(StudentSemesterResult.student_id == student.id)
        .order_by(StudentSemesterResult.semester_number)
    ))
    history = _history(db, student.id)
    latest_correction = {}
    for action in history:
        if action.action == "correction_requested" and action.section not in latest_correction:
            latest_correction[action.section] = action.reason
    completion_fields = [
        bool(user.full_name.strip()), bool(student.register_number), bool(profile.phone),
        bool(profile.skills), bool(profile.programming_languages), bool(profile.certifications),
        bool(profile.projects), bool(profile.internships), academic.cgpa is not None,
        academic.total_backlogs is not None, bool(semesters), bool(department.name), bool(batch.name),
    ]
    return StudentProfileResponse(
        student_id=student.id, full_name=user.full_name, email=user.email,
        register_number=student.register_number, department_id=department.id,
        department_name=department.name, academic_batch_id=batch.id, academic_batch_name=batch.name,
        phone=profile.phone, skills=profile.skills, programming_languages=profile.programming_languages,
        certifications=profile.certifications, projects=profile.projects, internships=profile.internships,
        profile_status=profile.verification_status, academic_status=academic.verification_status,
        profile_completion_percent=round(100 * sum(completion_fields) / len(completion_fields)),
        profile_correction_reason=latest_correction.get("profile"),
        academic_correction_reason=latest_correction.get("academic"),
        cgpa=academic.cgpa, tenth_percent=academic.tenth_percent,
        twelfth_percent=academic.twelfth_percent, diploma_percent=academic.diploma_percent,
        is_placed=academic.is_placed, placed_company=academic.placed_company,
        active_backlogs=academic.active_backlogs, total_backlogs=academic.total_backlogs,
        semester_results=[{
            "semester_number": item.semester_number, "gpa": item.gpa,
            "active_backlogs": item.active_backlogs, "total_backlogs": item.total_backlogs,
        } for item in semesters], history=history,
    )


def _context_by_student_user_id(db: Session, student_user_id: UUID):
    row = db.execute(
        select(Student, User, Department, AcademicBatch)
        .join(User, User.id == Student.user_id)
        .join(Department, Department.id == Student.department_id)
        .join(AcademicBatch, AcademicBatch.id == Student.academic_batch_id)
        .where(Student.user_id == student_user_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Student record not found")
    return row


def _require_coordinator_scope(db: Session, coordinator: User, student: Student):
    assigned = db.scalar(select(CoordinatorDepartmentAssignment.id).where(
        CoordinatorDepartmentAssignment.coordinator_id == coordinator.id,
        CoordinatorDepartmentAssignment.department_id == student.department_id,
        CoordinatorDepartmentAssignment.is_active.is_(True),
    ))
    if assigned is None:
        raise HTTPException(status_code=404, detail="Student record not found")


def _verification_list(db: Session, department_ids: list[UUID] | None, status_filter: str | None):
    query = (
        select(Student, User, Department, AcademicBatch, StudentProfile, StudentAcademicRecord)
        .join(User, User.id == Student.user_id)
        .join(Department, Department.id == Student.department_id)
        .join(AcademicBatch, AcademicBatch.id == Student.academic_batch_id)
        .join(StudentProfile, StudentProfile.student_id == Student.id)
        .outerjoin(StudentAcademicRecord, StudentAcademicRecord.student_id == Student.id)
        .where(Student.status == "active")
        .order_by(StudentProfile.submitted_at.desc(), User.full_name.asc())
    )
    if department_ids is not None:
        if not department_ids:
            return []
        query = query.where(Student.department_id.in_(department_ids))
    if status_filter:
        if status_filter not in {"pending_review", "correction_requested", "approved", "rejected", "not_submitted"}:
            raise HTTPException(status_code=422, detail="Unknown verification status")
        query = query.where(
            (StudentProfile.verification_status == status_filter)
            | (StudentAcademicRecord.verification_status == status_filter)
        )
    result = []
    for student, user, department, batch, profile, academic in db.execute(query):
        response = _profile_response(db, (student, user, department, batch), profile, academic)
        result.append(VerificationListItem(
            student_id=student.user_id, full_name=user.full_name, email=user.email,
            register_number=student.register_number, department_name=department.name,
            academic_batch_name=batch.name, profile_status=response.profile_status,
            academic_status=response.academic_status,
            profile_completion_percent=response.profile_completion_percent,
            submitted_at=max(filter(None, [profile.submitted_at, academic.submitted_at]), default=None),
        ))
    return result


@student_router.get("", response_model=StudentProfileResponse)
def get_my_profile(user: User = Depends(require_roles("student")), db: Session = Depends(get_db)):
    return _profile_response(db, _student_context(db, user))


@student_router.put("", response_model=StudentProfileResponse)
def save_my_profile(payload: ProfileDraftRequest, user: User = Depends(require_roles("student")),
                    db: Session = Depends(get_db)):
    student, account, _, _ = _student_context(db, user)
    profile, academic = _ensure_records(db, student)
    profile_fields = ("phone", "skills", "programming_languages", "certifications", "projects", "internships")
    changed_profile = False
    for field in profile_fields:
        value = getattr(payload, field)
        if getattr(profile, field) != value:
            setattr(profile, field, value)
            changed_profile = True
    if payload.full_name is not None and account.full_name != payload.full_name:
        account.full_name = payload.full_name
        changed_profile = True
    if changed_profile and profile.verification_status in {"approved", "pending_review"}:
        profile.verification_status = "not_submitted"
        profile.submitted_at = None
    changed_academic = (academic.cgpa != payload.cgpa
                        or academic.tenth_percent != payload.tenth_percent
                        or academic.twelfth_percent != payload.twelfth_percent
                        or academic.diploma_percent != payload.diploma_percent
                        or academic.active_backlogs != payload.active_backlogs
                        or academic.total_backlogs != payload.total_backlogs)
    academic.cgpa = payload.cgpa
    academic.tenth_percent = payload.tenth_percent
    academic.twelfth_percent = payload.twelfth_percent
    academic.diploma_percent = payload.diploma_percent
    academic.active_backlogs = payload.active_backlogs
    academic.total_backlogs = payload.total_backlogs
    if changed_academic and academic.verification_status in {"approved", "pending_review"}:
        academic.verification_status = "not_submitted"
        academic.submitted_at = None
    existing = {item.semester_number: item for item in db.scalars(
        select(StudentSemesterResult).where(StudentSemesterResult.student_id == student.id)
    )}
    incoming = {item.semester_number: item for item in payload.semester_results}
    changed_semesters = set(existing) != set(incoming)
    for semester_number, value in incoming.items():
        record = existing.get(semester_number)
        if record is None:
            record = StudentSemesterResult(student_id=student.id, semester_number=semester_number)
            db.add(record)
            changed_semesters = True
        if (record.gpa != value.gpa or record.active_backlogs != value.active_backlogs
                or record.total_backlogs != value.total_backlogs):
            changed_semesters = True
            record.gpa = value.gpa
            record.active_backlogs = value.active_backlogs
            record.total_backlogs = value.total_backlogs
    for semester_number, record in existing.items():
        if semester_number not in incoming:
            db.delete(record)
    if changed_semesters and academic.verification_status in {"approved", "pending_review"}:
        academic.verification_status = "not_submitted"
        academic.submitted_at = None
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=422, detail="The profile contains invalid or conflicting academic data") from error
    return _profile_response(db, (student, account, *_student_context(db, user)[2:]))


@student_router.post("/resume", response_model=StudentResumeResponse)
async def upload_my_resume(
    resume: UploadFile = File(...),
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student, _, _, _ = _student_context(db, user)
    content = await resume.read((settings.max_upload_mb * 1024 * 1024) + 1)
    await resume.close()

    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"PDF exceeds the {settings.max_upload_mb} MB upload limit")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="The uploaded file is not a valid PDF")

    try:
        stored_path, original_filename = save_resume_pdf(content, resume.filename or "resume.pdf")
        extracted_text = extract_pdf_text(content)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    existing = db.scalar(select(StudentResume).where(StudentResume.student_id == student.id))
    old_path = Path(existing.stored_path) if existing else None
    if existing is None:
        existing = StudentResume(student_id=student.id)
        db.add(existing)

    existing.original_filename = original_filename
    existing.stored_path = str(stored_path)
    existing.file_size_bytes = len(content)
    existing.extracted_text = extracted_text or None
    existing.uploaded_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(existing)
    except Exception:
        db.rollback()
        stored_path.unlink(missing_ok=True)
        raise

    if old_path and old_path != stored_path:
        old_path.unlink(missing_ok=True)
    return existing


@student_router.get("/resume", response_model=StudentResumeResponse | None)
def get_my_resume(
    download: bool = Query(default=False),
    user: User = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    student, _, _, _ = _student_context(db, user)
    resume = db.scalar(select(StudentResume).where(StudentResume.student_id == student.id))
    if resume is None:
        if download:
            raise HTTPException(status_code=404, detail="No resume uploaded")
        return None

    if download:
        stored_path = Path(resume.stored_path)
        if not stored_path.is_file():
            raise HTTPException(status_code=404, detail="The uploaded resume file is missing")
        return FileResponse(
            stored_path,
            media_type="application/pdf",
            filename=resume.original_filename,
        )
    return resume


@student_router.post("/submit", response_model=StudentProfileResponse)
def submit_my_profile(user: User = Depends(require_roles("student")), db: Session = Depends(get_db)):
    student, account, department, batch = _student_context(db, user)
    profile, academic = _ensure_records(db, student)
    if not profile.phone or len(profile.phone) < 7 or not account.full_name.strip():
        raise HTTPException(status_code=422, detail="Add your full name and a valid phone number before submitting")
    if academic.cgpa is None:
        raise HTTPException(status_code=422, detail="Enter your current CGPA before submitting academic information")
    now = datetime.now(timezone.utc)
    submitted_sections = 0
    for section, record in (("profile", profile), ("academic", academic)):
        if record.verification_status in {"pending_review", "approved"}:
            continue
        was_returned = record.verification_status in {"correction_requested", "rejected"}
        record.verification_status = "pending_review"
        record.submitted_at = now
        submitted_sections += 1
        db.add(ProfileVerificationAction(
            student_id=student.id, section=section,
            action="resubmitted" if was_returned else "submitted", actor_id=user.id,
        ))
    if not submitted_sections:
        raise HTTPException(status_code=409, detail="This profile is already pending coordinator review")
    db.commit()
    return _profile_response(db, (student, account, department, batch), profile, academic)


@coordinator_router.get("", response_model=list[VerificationListItem])
def coordinator_verifications(status: str | None = Query(default="pending_review"),
                              user: User = Depends(require_roles("coordinator")), db: Session = Depends(get_db)):
    departments = list(db.scalars(select(CoordinatorDepartmentAssignment.department_id).where(
        CoordinatorDepartmentAssignment.coordinator_id == user.id,
        CoordinatorDepartmentAssignment.is_active.is_(True),
    )))
    return _verification_list(db, departments, status)


@coordinator_router.get("/{student_user_id}", response_model=StudentProfileResponse)
def coordinator_verification_detail(student_user_id: UUID,
                                    user: User = Depends(require_roles("coordinator")),
                                    db: Session = Depends(get_db)):
    row = _context_by_student_user_id(db, student_user_id)
    _require_coordinator_scope(db, user, row[0])
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == row[0].id))
    academic = db.scalar(select(StudentAcademicRecord).where(StudentAcademicRecord.student_id == row[0].id))
    if profile is None or academic is None:
        raise HTTPException(status_code=404, detail="Student has not submitted profile information")
    return _profile_response(db, row, profile, academic)


@coordinator_router.post("/{student_user_id}/review", response_model=StudentProfileResponse)
def review_student_profile(student_user_id: UUID, payload: ReviewActionRequest,
                           user: User = Depends(require_roles("coordinator")), db: Session = Depends(get_db)):
    row = _context_by_student_user_id(db, student_user_id)
    student = row[0]
    _require_coordinator_scope(db, user, student)
    record = db.scalar(select(StudentProfile if payload.section == "profile" else StudentAcademicRecord)
                       .where((StudentProfile if payload.section == "profile" else StudentAcademicRecord).student_id == student.id))
    if record is None:
        raise HTTPException(status_code=404, detail="Student has not submitted this information")
    if record.verification_status != "pending_review":
        raise HTTPException(status_code=409, detail="Only submitted information can be reviewed")
    record.verification_status = payload.action
    db.add(ProfileVerificationAction(
        student_id=student.id, section=payload.section, action=payload.action,
        actor_id=user.id, reason=payload.reason,
    ))
    db.commit()
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == student.id))
    academic = db.scalar(select(StudentAcademicRecord).where(StudentAcademicRecord.student_id == student.id))
    return _profile_response(db, row, profile, academic)


@admin_router.get("", response_model=list[VerificationListItem])
def administrator_verifications(status: str | None = Query(default=None),
                                 user: User = Depends(require_roles("administrator")), db: Session = Depends(get_db)):
    return _verification_list(db, None, status)


@admin_router.get("/{student_user_id}", response_model=StudentProfileResponse)
def administrator_verification_detail(student_user_id: UUID,
                                      user: User = Depends(require_roles("administrator")),
                                      db: Session = Depends(get_db)):
    row = _context_by_student_user_id(db, student_user_id)
    profile = db.scalar(select(StudentProfile).where(StudentProfile.student_id == row[0].id))
    academic = db.scalar(select(StudentAcademicRecord).where(StudentAcademicRecord.student_id == row[0].id))
    if profile is None or academic is None:
        raise HTTPException(status_code=404, detail="Student has not submitted profile information")
    return _profile_response(db, row, profile, academic)
