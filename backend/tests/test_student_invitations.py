import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.auth import dashboard_router
from app.auth.dependencies import require_roles
from app.auth.router import change_password, login as login_user
from app.auth.security import verify_password
from app.core.config import settings
from app.database.base import Base
from app.invitations import admin_router as invitation_router
from app.invitations.mailer import DeliveryResult, decrypt_temporary_password
from app.invitations.service import history, issue_one, list_eligible, retry_one
from app.models.academic import AcademicBatch, Department, Student
from app.models.invitation import StudentInvitation, StudentInvitationAttempt
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.schemas.auth import ChangePasswordRequest, LoginRequest


@compiles(UUID, "sqlite")
def compile_postgres_uuid_for_sqlite(type_, compiler, **kwargs):
    return "CHAR(36)"


def _foreign_keys(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")


class StudentInvitationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        path = Path(self.temp_dir.name) / "invitation-test.db"
        self.engine = create_engine(f"sqlite:///{path}")
        event.listen(self.engine, "connect", _foreign_keys)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = self._user("admin@test.invalid", "administrator", "existing-admin-hash")
        self.coordinator = self._user("coordinator@test.invalid", "coordinator", "existing-coordinator-hash")
        self.department = Department(name="Computing", code="CSE", is_active=True)
        self.batch = AcademicBatch(name="2024-2028", start_year=2024, end_year=2028, status="active")
        self.db.add_all([self.department, self.batch]); self.db.commit()
        self.db.refresh(self.department); self.db.refresh(self.batch)
        self.encryption_key = SecretStr(Fernet.generate_key().decode())

    def tearDown(self):
        self.db.close(); self.engine.dispose(); self.temp_dir.cleanup()

    def _user(self, email, role, password_hash):
        user = User(email=email, full_name=role.title(), password_hash=password_hash,
                    role=role, is_active=True, must_change_password=False)
        self.db.add(user); self.db.commit(); self.db.refresh(user)
        return user

    def _approved(self, email=None, register="REG-01", name="Student Name"):
        email = email or f"student-{uuid4().hex[:8]}@college.example"
        submission = StudentOnboardingSubmission(
            coordinator_id=self.coordinator.id, department_id=self.department.id,
            academic_batch_id=self.batch.id, original_filename="approved.xlsx", file_size_bytes=512,
            status="approved", total_rows=1, valid_rows=1, invalid_rows=0, duplicate_rows=0,
        )
        self.db.add(submission); self.db.flush()
        row = StudentOnboardingRow(
            submission_id=submission.id, row_number=2, email_raw=email,
            email_normalized=email.strip().casefold(), register_number_raw=register,
            register_number_normalized=register.casefold() if register else None,
            student_name=name, validation_status="valid", validation_errors=[], is_approved=True,
        )
        self.db.add(row); self.db.commit(); self.db.refresh(row)
        return row

    def _settings(self):
        return patch.object(settings, "invitation_encryption_key", self.encryption_key)

    def test_issue_creates_one_student_account_and_sends_unique_hashed_password(self):
        row = self._approved("one@college.example", "CSE-001")
        sent = []
        def accept(email, name, password):
            sent.append((email, name, password))
            return DeliveryResult("sent", "Email accepted by the configured SMTP server.")
        with self._settings(), patch("app.invitations.service.send_invitation", side_effect=accept):
            result = issue_one(self.db, row.id)
        self.assertEqual(result.status, "sent")
        self.assertEqual(result.email, "one@college.example")
        self.assertNotIn(sent[0][2], str(result.model_dump()))
        self.assertGreaterEqual(len(sent[0][2]), 24)
        user = self.db.scalar(select(User).where(User.email == "one@college.example"))
        student = self.db.scalar(select(Student).where(Student.user_id == user.id))
        invitation = self.db.scalar(select(StudentInvitation).where(StudentInvitation.onboarding_row_id == row.id))
        self.assertEqual(user.role, "student")
        self.assertTrue(user.must_change_password)
        self.assertTrue(verify_password(sent[0][2], user.password_hash))
        auth_result = login_user(LoginRequest(email="one@college.example", password=sent[0][2]), self.db)
        self.assertEqual(auth_result.user.role, "student")
        self.assertTrue(auth_result.user.must_change_password)
        self.assertEqual((student.department_id, student.academic_batch_id, student.register_number),
                         (self.department.id, self.batch.id, "CSE-001"))
        self.assertIsNone(invitation.credential_ciphertext)
        self.assertEqual(invitation.status, "sent")
        self.assertEqual(invitation.attempt_count, 1)
        self.assertEqual(self.db.scalar(select(func.count(User.id))), 3)
        self.assertEqual(self.admin.password_hash, "existing-admin-hash")
        self.assertEqual(self.coordinator.password_hash, "existing-coordinator-hash")

    def test_bulk_issue_and_repeated_request_are_idempotent(self):
        rows = [self._approved(f"bulk-{n}@college.example", f"B-{n}") for n in range(2)]
        with self._settings(), patch("app.invitations.service.send_invitation",
                                     return_value=DeliveryResult("sent", "accepted")):
            results = [issue_one(self.db, row.id) for row in rows]
            repeated = issue_one(self.db, rows[0].id)
        self.assertEqual([result.status for result in results], ["sent", "sent"])
        self.assertEqual(repeated.status, "already_invited")
        self.assertEqual(self.db.scalar(select(func.count(User.id))), 4)
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitation.id))), 2)
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitationAttempt.id))), 2)

    def test_unapproved_row_and_existing_account_are_never_created_or_overwritten(self):
        pending = self._approved("pending@college.example")
        pending.is_approved = False
        pending.validation_status = "invalid"
        self.db.commit()
        existing = self._user("exists@college.example", "student", "preserve-this-hash")
        approved = self._approved("EXISTS@COLLEGE.EXAMPLE", "REG-EXISTING")
        with self._settings(), patch("app.invitations.service.send_invitation") as send:
            denied = issue_one(self.db, pending.id)
            collision = issue_one(self.db, approved.id)
        self.assertEqual(denied.status, "not_approved")
        self.assertEqual(collision.status, "account_exists")
        self.assertEqual(self.db.get(User, existing.id).password_hash, "preserve-this-hash")
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitation.id))), 0)
        send.assert_not_called()

    def test_failed_delivery_retry_reuses_same_password_without_duplicate_account(self):
        row = self._approved("retry@college.example")
        observed = []
        def fail_then_accept(email, name, password):
            observed.append(password)
            if len(observed) == 1:
                raise RuntimeError("smtp_connection_failed")
            return DeliveryResult("sent", "accepted")
        with self._settings(), patch("app.invitations.service.send_invitation", side_effect=fail_then_accept):
            failed = issue_one(self.db, row.id)
            invitation = self.db.get(StudentInvitation, failed.invitation_id)
            saved_password = decrypt_temporary_password(invitation.credential_ciphertext)
            retried = retry_one(self.db, invitation.id)
        self.assertEqual(failed.status, "failed")
        self.assertEqual(retried.status, "sent")
        self.assertEqual(observed, [saved_password, saved_password])
        self.assertEqual(self.db.scalar(select(func.count(User.id))), 3)
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitation.id))), 1)
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitationAttempt.id))), 2)
        self.assertIsNone(self.db.get(StudentInvitation, invitation.id).credential_ciphertext)
        self.db.close()
        self.db = Session(self.engine, expire_on_commit=False)
        persisted = history(self.db, invitation.id)
        self.assertEqual(persisted.status, "sent")
        self.assertEqual(persisted.attempt_count, 2)
        self.assertEqual(len(persisted.attempts), 2)

    def test_password_regeneration_is_explicit_and_updates_existing_account_only(self):
        row = self._approved("rotate@college.example")
        passwords = []
        def fail(email, name, password):
            passwords.append(password)
            raise RuntimeError("smtp_connection_failed")
        with self._settings(), patch("app.invitations.service.send_invitation", side_effect=fail):
            first = issue_one(self.db, row.id)
            invitation = self.db.get(StudentInvitation, first.invitation_id)
            result = retry_one(self.db, invitation.id, regenerate_password=True)
        user = self.db.get(User, invitation.user_id)
        self.assertEqual(result.status, "failed")
        self.assertNotEqual(passwords[0], passwords[1])
        self.assertFalse(verify_password(passwords[0], user.password_hash))
        self.assertTrue(verify_password(passwords[1], user.password_hash))
        self.assertTrue(user.must_change_password)
        self.assertEqual(self.db.scalar(select(func.count(User.id))), 3)
        self.assertEqual(self.db.scalar(select(func.count(StudentInvitation.id))), 1)

    def test_local_preview_is_never_marked_sent_and_activation_clears_credential(self):
        row = self._approved("preview@college.example")
        delivered_password = []
        def preview(email, name, password):
            delivered_password.append(password)
            return DeliveryResult("previewed", "accepted by local Mailpit; not externally delivered")
        with self._settings(), patch("app.invitations.service.send_invitation", side_effect=preview):
            result = issue_one(self.db, row.id)
        user = self.db.scalar(select(User).where(User.email == "preview@college.example"))
        invitation = self.db.get(StudentInvitation, result.invitation_id)
        self.assertEqual(result.status, "previewed")
        self.assertIsNone(invitation.accepted_at)
        self.assertIsNotNone(invitation.credential_ciphertext)
        self.assertTrue(user.must_change_password)
        with self.assertRaises(HTTPException):
            require_roles("student")(user)
        changed = change_password(ChangePasswordRequest(current_password=delivered_password[0],
                                                         new_password="A-New-Secure-Passphrase-2026"),
                                  self.db, user)
        self.assertFalse(changed.must_change_password)
        self.assertIsNotNone(self.db.get(StudentInvitation, invitation.id).activated_at)
        self.assertIsNone(self.db.get(StudentInvitation, invitation.id).credential_ciphertext)
        dashboard = dashboard_router.student_dashboard(changed)
        self.assertEqual(dashboard["role"], "student")
        self.assertIs(require_roles("student")(changed), changed)

    def test_missing_encryption_key_creates_no_account(self):
        row = self._approved("nokey@college.example")
        with patch.object(settings, "invitation_encryption_key", None):
            result = issue_one(self.db, row.id)
        self.assertEqual(result.status, "configuration_error")
        self.assertEqual(self.db.scalar(select(func.count(User.id))), 2)
        self.assertEqual(self.db.scalar(select(func.count(Student.id))), 0)

    def test_eligible_filters_and_invitation_history(self):
        row = self._approved("history@college.example", "HIST-77")
        listed = list_eligible(self.db, search="hist-77", department_id=self.department.id,
                               batch_id=self.batch.id)
        self.assertEqual([item.onboarding_row_id for item in listed], [row.id])
        with self._settings(), patch("app.invitations.service.send_invitation",
                                     return_value=DeliveryResult("sent", "accepted")):
            result = issue_one(self.db, row.id)
        record = history(self.db, result.invitation_id)
        self.assertEqual(record.status, "sent")
        self.assertEqual(record.attempt_count, 1)
        self.assertEqual(len(record.attempts), 1)

    def test_invitation_routes_require_administrator_role(self):
        route = next(route for route in invitation_router.router.routes
                     if getattr(route, "path", None) == "/api/v1/admin/invitations"
                     and "POST" in getattr(route, "methods", set()))
        guard = next(dep.call for dep in route.dependant.dependencies
                     if getattr(dep.call, "__name__", "") == "role_guard")
        for user in (self.coordinator, self._user("student@test.invalid", "student", "test-hash")):
            with self.assertRaises(HTTPException) as denied:
                guard(user)
            self.assertEqual(denied.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
