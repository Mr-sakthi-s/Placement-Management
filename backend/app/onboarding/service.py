from collections import Counter
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.academic import AcademicBatch, Department, Student
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.onboarding.excel import ParsedOnboardingRow

OPEN_REVIEW_STATUSES = ("submitted", "under_review", "approved")
ADMIN_VISIBLE_STATUSES = ("submitted", "under_review", "changes_requested", "approved", "rejected")


def validation_counts(rows: list[ParsedOnboardingRow] | list[StudentOnboardingRow]) -> dict[str, int]:
    counts = Counter(row.validation_status for row in rows)
    return {
        "total_rows": len(rows),
        "valid_rows": counts["valid"],
        "invalid_rows": counts["invalid"],
        "duplicate_rows": counts["duplicate"],
    }


def create_row_models(submission_id: UUID, parsed_rows: list[ParsedOnboardingRow]) -> list[StudentOnboardingRow]:
    return [StudentOnboardingRow(
        submission_id=submission_id,
        row_number=row.row_number,
        email_raw=row.email_raw,
        email_normalized=row.email_normalized,
        register_number_raw=row.register_number_raw,
        register_number_normalized=row.register_number_normalized,
        student_name=row.student_name,
        validation_status=row.validation_status,
        validation_errors=row.validation_errors,
        is_approved=False,
    ) for row in parsed_rows]


def cross_submission_conflicts(db: Session, submission: StudentOnboardingSubmission):
    rows = list(db.scalars(select(StudentOnboardingRow).where(StudentOnboardingRow.submission_id == submission.id)))
    emails = {row.email_normalized for row in rows if row.email_normalized}
    registers = {row.register_number_normalized for row in rows if row.register_number_normalized}
    if not emails and not registers:
        return []
    matching = []
    if emails:
        matching.append(StudentOnboardingRow.email_normalized.in_(emails))
    if registers:
        matching.append(StudentOnboardingRow.register_number_normalized.in_(registers))
    query = (select(StudentOnboardingSubmission, StudentOnboardingRow, Department, AcademicBatch)
             .join(StudentOnboardingRow, StudentOnboardingRow.submission_id == StudentOnboardingSubmission.id)
             .join(Department, Department.id == StudentOnboardingSubmission.department_id)
             .join(AcademicBatch, AcademicBatch.id == StudentOnboardingSubmission.academic_batch_id)
             .where(
                 StudentOnboardingSubmission.id != submission.id,
                 StudentOnboardingSubmission.status.in_(OPEN_REVIEW_STATUSES),
                 or_(*matching),
             )
             .order_by(StudentOnboardingSubmission.created_at.asc(), StudentOnboardingRow.row_number.asc()))
    results = []
    for other_submission, row, department, batch in db.execute(query):
        matching_types = []
        if row.email_normalized and row.email_normalized in emails:
            matching_types.append("email")
        if row.register_number_normalized and row.register_number_normalized in registers:
            matching_types.append("register_number")
        results.append((other_submission, row, department, batch, matching_types))
    return results


def registered_conflicts(db: Session, rows: list[StudentOnboardingRow]) -> dict[UUID, list[dict[str, str]]]:
    emails = {row.email_normalized for row in rows if row.email_normalized}
    registers = {row.register_number_normalized for row in rows if row.register_number_normalized}
    existing_emails = set()
    existing_registers = set()
    if emails:
        existing_emails = set(db.scalars(select(func.lower(func.trim(User.email))).where(
            func.lower(func.trim(User.email)).in_(emails)
        )))
    if registers:
        existing_registers = set(db.scalars(select(func.lower(func.trim(Student.register_number))).where(
            Student.register_number.is_not(None),
            func.lower(func.trim(Student.register_number)).in_(registers),
        )))
    conflicts = {}
    for row in rows:
        reasons = []
        if row.email_normalized in existing_emails:
            reasons.append({"code": "already_registered_email", "message": "This email is already registered"})
        if row.register_number_normalized in existing_registers:
            reasons.append({"code": "register_number_exists", "message": "This register number is already registered"})
        if reasons:
            conflicts[row.id] = reasons
    return conflicts
