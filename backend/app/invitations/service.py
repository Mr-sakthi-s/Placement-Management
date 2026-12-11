from datetime import datetime, timezone
import secrets
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.invitations.mailer import (
    InvitationConfigurationError, InvitationCredentialError,
    decrypt_temporary_password, encrypt_temporary_password, send_invitation,
)
from app.models.academic import AcademicBatch, Department, Student
from app.models.invitation import StudentInvitation, StudentInvitationAttempt
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.schemas.invitations import (
    InvitationAttemptResponse, InvitationEligibleStudent, InvitationHistoryResponse,
    InvitationResult,
)


def _current_status(invitation: StudentInvitation | None, user: User | None) -> str:
    if invitation is None:
        return "account_exists" if user is not None else "approved_not_invited"
    if invitation.activated_at is not None or (user is not None and not user.must_change_password):
        return "activated"
    return invitation.status


def list_eligible(db: Session, *, department_id: UUID | None = None,
                  batch_id: UUID | None = None, search: str | None = None,
                  status_filter: str | None = None) -> list[InvitationEligibleStudent]:
    query = (select(StudentOnboardingRow, StudentOnboardingSubmission, Department, AcademicBatch,
                    StudentInvitation, User)
             .join(StudentOnboardingSubmission, StudentOnboardingSubmission.id == StudentOnboardingRow.submission_id)
             .join(Department, Department.id == StudentOnboardingSubmission.department_id)
             .join(AcademicBatch, AcademicBatch.id == StudentOnboardingSubmission.academic_batch_id)
             .outerjoin(StudentInvitation, StudentInvitation.onboarding_row_id == StudentOnboardingRow.id)
             .outerjoin(User, func.lower(func.trim(User.email)) == StudentOnboardingRow.email_normalized)
             .where(StudentOnboardingSubmission.status == "approved",
                    StudentOnboardingRow.is_approved.is_(True))
             .order_by(Department.name.asc(), AcademicBatch.start_year.desc(),
                       StudentOnboardingRow.email_normalized.asc()))
    if department_id:
        query = query.where(StudentOnboardingSubmission.department_id == department_id)
    if batch_id:
        query = query.where(StudentOnboardingSubmission.academic_batch_id == batch_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.where(
            StudentOnboardingRow.email_normalized.ilike(pattern)
            | StudentOnboardingRow.register_number_normalized.ilike(pattern)
        )
    records = []
    for row, submission, department, batch, invitation, user in db.execute(query.limit(5000)):
        current_status = _current_status(invitation, user)
        if current_status == "approved_not_invited" and (not department.is_active or batch.status != "active"):
            current_status = "academic_record_inactive"
        if status_filter and current_status != status_filter:
            continue
        records.append(InvitationEligibleStudent(
            onboarding_row_id=row.id,
            invitation_id=invitation.id if invitation else None,
            user_id=user.id if user else None,
            email=row.email_normalized,
            register_number=row.register_number_raw,
            student_name=row.student_name,
            department_id=department.id,
            department_name=department.name,
            batch_id=batch.id,
            batch_name=batch.name,
            status=current_status,
            attempt_count=invitation.attempt_count if invitation else 0,
            last_attempt_at=invitation.last_attempt_at if invitation else None,
            activated_at=invitation.activated_at if invitation else None,
            last_error_code=invitation.last_error_code if invitation else None,
            eligible=current_status == "approved_not_invited" and department.is_active and batch.status == "active",
        ))
    return records


def _email_for_row(db: Session, row: StudentOnboardingRow) -> str:
    return (row.email_normalized or "").strip().casefold()


def _send_and_record(db: Session, invitation: StudentInvitation, user: User,
                     email: str, display_name: str,
                     *, credential_regenerated: bool = False) -> InvitationResult:
    now = datetime.now(timezone.utc)
    invitation.attempt_count += 1
    invitation.last_attempt_at = now
    try:
        if not invitation.credential_ciphertext:
            raise InvitationCredentialError("Saved invitation credential is unavailable")
        temporary_password = decrypt_temporary_password(invitation.credential_ciphertext)
        delivery = send_invitation(email, display_name, temporary_password)
        invitation.status = delivery.outcome
        invitation.last_error_code = None
        if delivery.outcome == "sent":
            invitation.accepted_at = now
            invitation.credential_ciphertext = None
        db.add(StudentInvitationAttempt(invitation_id=invitation.id,
                                        outcome=delivery.outcome, error_code=None,
                                        credential_regenerated=credential_regenerated))
        detail = delivery.detail
    except InvitationConfigurationError:
        invitation.status = "failed"
        invitation.last_error_code = "email_configuration_error"
        db.add(StudentInvitationAttempt(invitation_id=invitation.id, outcome="failed",
                                        error_code=invitation.last_error_code,
                                        credential_regenerated=credential_regenerated))
        detail = "Email delivery is not configured correctly. Check the local email settings."
    except InvitationCredentialError:
        invitation.status = "failed"
        invitation.last_error_code = "credential_unavailable"
        db.add(StudentInvitationAttempt(invitation_id=invitation.id, outcome="failed",
                                        error_code=invitation.last_error_code,
                                        credential_regenerated=credential_regenerated))
        detail = "The encrypted temporary credential is unavailable. Use the explicit regenerate-and-retry action."
    except RuntimeError as exc:
        allowed_codes = {"smtp_auth_failed", "smtp_recipient_rejected", "smtp_rejected",
                         "smtp_temporary_failure", "smtp_connection_failed"}
        code = str(exc) if str(exc) in allowed_codes else "smtp_delivery_failed"
        invitation.status = "failed"
        invitation.last_error_code = code
        db.add(StudentInvitationAttempt(invitation_id=invitation.id, outcome="failed", error_code=code,
                                        credential_regenerated=credential_regenerated))
        detail = "The email server did not accept the invitation. The student account is retained; retry is available."
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    db.refresh(invitation)
    return InvitationResult(onboarding_row_id=invitation.onboarding_row_id,
                            invitation_id=invitation.id, email=email,
                            status=invitation.status, detail=detail)


def issue_one(db: Session, row_id: UUID) -> InvitationResult:
    row = db.scalar(select(StudentOnboardingRow).where(
        StudentOnboardingRow.id == row_id
    ).with_for_update())
    if row is None:
        return InvitationResult(onboarding_row_id=row_id, invitation_id=None, email=None,
                                status="not_found", detail="Approved onboarding record was not found.")
    email = _email_for_row(db, row)
    submission = db.get(StudentOnboardingSubmission, row.submission_id)
    if (not row.is_approved or row.validation_status != "valid" or submission is None
            or submission.status != "approved" or not email):
        return InvitationResult(onboarding_row_id=row.id, invitation_id=None, email=email or None,
                                status="not_approved", detail="Only approved onboarding rows can be invited.")
    invitation = db.scalar(select(StudentInvitation).where(
        StudentInvitation.onboarding_row_id == row.id))
    existing_user = db.scalar(select(User).where(func.lower(func.trim(User.email)) == email))
    if invitation is not None:
        return InvitationResult(onboarding_row_id=row.id, invitation_id=invitation.id, email=email,
                                status="already_invited", detail="This onboarding record already has an invitation. Use retry for a failed delivery.")
    if existing_user is not None:
        return InvitationResult(onboarding_row_id=row.id, invitation_id=None, email=email,
                                status="account_exists", detail="An account already uses this email. It was not changed.")

    department = db.get(Department, submission.department_id)
    batch = db.get(AcademicBatch, submission.academic_batch_id)
    if department is None or not department.is_active or batch is None or batch.status != "active":
        return InvitationResult(onboarding_row_id=row.id, invitation_id=None, email=email,
                                status="academic_record_inactive", detail="The approved department or batch is inactive; no account was created.")

    temporary_password = secrets.token_urlsafe(24)
    try:
        ciphertext = encrypt_temporary_password(temporary_password)
    except InvitationConfigurationError:
        return InvitationResult(onboarding_row_id=row.id, invitation_id=None, email=email,
                                status="configuration_error", detail="Invitation encryption is not configured; no account was created.")

    display_name = (row.student_name or "").strip() or email.split("@", 1)[0]
    display_name = display_name[:160]
    user = User(email=email, full_name=display_name, password_hash=hash_password(temporary_password),
                role="student", is_active=True, must_change_password=True)
    db.add(user)
    try:
        db.flush()
        student = Student(
            user_id=user.id,
            department_id=submission.department_id,
            academic_batch_id=submission.academic_batch_id,
            register_number=(row.register_number_raw or "").strip() or None,
            status="active",
        )
        invitation = StudentInvitation(onboarding_row_id=row.id, user_id=user.id,
                                       status="pending", credential_ciphertext=ciphertext)
        db.add_all([student, invitation])
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_user = db.scalar(select(User).where(func.lower(func.trim(User.email)) == email))
        return InvitationResult(onboarding_row_id=row.id, invitation_id=None, email=email,
                                status="account_exists" if existing_user else "creation_conflict",
                                detail="An account or academic record conflict prevented invitation creation. Existing records were left unchanged.")
    db.refresh(invitation)
    return _send_and_record(db, invitation, user, email, display_name)


def retry_one(db: Session, invitation_id: UUID, *, regenerate_password: bool = False) -> InvitationResult:
    invitation = db.scalar(select(StudentInvitation).where(
        StudentInvitation.id == invitation_id).with_for_update())
    if invitation is None:
        return InvitationResult(onboarding_row_id=None, invitation_id=None, email=None,
                                status="not_found", detail="Invitation was not found.")
    user = db.get(User, invitation.user_id)
    row = db.get(StudentOnboardingRow, invitation.onboarding_row_id)
    if user is None or row is None:
        return InvitationResult(onboarding_row_id=invitation.onboarding_row_id,
                                invitation_id=invitation.id, email=None,
                                status="account_unavailable", detail="The invitation account or onboarding record is unavailable.")
    if invitation.status == "sent" or not user.must_change_password or invitation.activated_at is not None:
        return InvitationResult(onboarding_row_id=row.id, invitation_id=invitation.id, email=user.email,
                                status="not_retryable", detail="This invitation was accepted or activated and cannot be resent.")
    if invitation.status not in {"failed", "pending", "previewed"}:
        return InvitationResult(onboarding_row_id=row.id, invitation_id=invitation.id, email=user.email,
                                status="not_retryable", detail="This invitation is not in a retryable state.")

    if regenerate_password:
        temporary_password = secrets.token_urlsafe(24)
        try:
            invitation.credential_ciphertext = encrypt_temporary_password(temporary_password)
        except InvitationConfigurationError:
            return InvitationResult(onboarding_row_id=row.id, invitation_id=invitation.id, email=user.email,
                                    status="configuration_error", detail="Invitation encryption is not configured; no password was changed.")
        user.password_hash = hash_password(temporary_password)
        user.must_change_password = True
        db.add(user)
        db.commit()
    display_name = user.full_name
    return _send_and_record(db, invitation, user, user.email, display_name,
                            credential_regenerated=regenerate_password)


def history(db: Session, invitation_id: UUID) -> InvitationHistoryResponse | None:
    invitation = db.get(StudentInvitation, invitation_id)
    if invitation is None:
        return None
    user = db.get(User, invitation.user_id)
    if user is not None and not user.must_change_password and invitation.activated_at is None:
        invitation.activated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(invitation)
    attempts = list(db.scalars(select(StudentInvitationAttempt).where(
        StudentInvitationAttempt.invitation_id == invitation.id
    ).order_by(StudentInvitationAttempt.created_at.asc())))
    return InvitationHistoryResponse(
        invitation_id=invitation.id,
        onboarding_row_id=invitation.onboarding_row_id,
        user_id=invitation.user_id,
        status=_current_status(invitation, user),
        attempt_count=invitation.attempt_count,
        created_at=invitation.created_at,
        last_attempt_at=invitation.last_attempt_at,
        accepted_at=invitation.accepted_at,
        activated_at=invitation.activated_at,
        last_error_code=invitation.last_error_code,
        attempts=[InvitationAttemptResponse(id=item.id, outcome=item.outcome,
                                            error_code=item.error_code,
                                            credential_regenerated=item.credential_regenerated,
                                            created_at=item.created_at)
                  for item in attempts],
    )
