import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.database.base import Base
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.profile import ProfileVerificationAction, StudentAcademicRecord, StudentProfile
from app.models.user import User
from app.profiles.router import (
    coordinator_verification_detail, coordinator_verifications, get_my_profile,
    review_student_profile, save_my_profile, submit_my_profile,
)
from app.schemas.profile import ProfileDraftRequest, ReviewActionRequest


@compiles(PGUUID, "sqlite")
def compile_uuid_for_sqlite(type_, compiler, **kwargs):
    return "CHAR(36)"


def _foreign_keys(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")


class ProfileVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'profile-test.db'}")
        event.listen(self.engine, "connect", _foreign_keys)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = self._user("admin@example.invalid", "administrator")
        self.coordinator = self._user("coordinator@example.invalid", "coordinator")
        self.student_user = self._user("student@example.invalid", "student")
        self.other_student_user = self._user("other@example.invalid", "student")
        self.department = Department(name="Computing", code="CSE", is_active=True)
        self.other_department = Department(name="Business", code="BUS", is_active=True)
        self.batch = AcademicBatch(name="2024-2028", start_year=2024, end_year=2028, status="active")
        self.db.add_all([self.department, self.other_department, self.batch]); self.db.commit()
        self.student = self._student(self.student_user, self.department, "CSE001")
        self.other_student = self._student(self.other_student_user, self.other_department, "BUS001")
        self.db.add(CoordinatorDepartmentAssignment(coordinator_id=self.coordinator.id,
                                                    department_id=self.department.id, is_active=True))
        self.db.commit()

    def tearDown(self):
        self.db.close(); self.engine.dispose(); self.temp_dir.cleanup()

    def _user(self, email, role):
        value = User(id=uuid4(), email=email, full_name=role.title(), password_hash="hash", role=role,
                     is_active=True, must_change_password=False)
        self.db.add(value); self.db.commit(); self.db.refresh(value)
        return value

    def _student(self, user, department, register_number):
        value = Student(id=uuid4(), user_id=user.id, department_id=department.id,
                        academic_batch_id=self.batch.id, register_number=register_number, status="active")
        self.db.add(value); self.db.commit(); self.db.refresh(value)
        return value

    def _complete_payload(self, **changes):
        values = {
            "full_name": "Student One", "phone": "+1 555 010 1234", "skills": "Python, SQL",
            "programming_languages": "Python", "certifications": "Cloud fundamentals",
            "projects": "Placement portal", "internships": "Summer internship", "cgpa": "8.45",
            "active_backlogs": 0, "total_backlogs": 1,
            "semester_results": [{"semester_number": 1, "gpa": "8.1", "active_backlogs": 0, "total_backlogs": 0}],
        }
        values.update(changes)
        return ProfileDraftRequest(**values)

    def test_complete_correction_resubmission_and_approval_workflow(self):
        draft = save_my_profile(self._complete_payload(), self.student_user, self.db)
        self.assertEqual(draft.profile_status, "not_submitted")
        self.assertEqual(draft.academic_status, "not_submitted")
        self.assertGreater(draft.profile_completion_percent, 50)
        submitted = submit_my_profile(self.student_user, self.db)
        self.assertEqual(submitted.profile_status, "pending_review")
        self.assertEqual(submitted.academic_status, "pending_review")
        queue = coordinator_verifications("pending_review", self.coordinator, self.db)
        self.assertEqual([item.student_id for item in queue], [self.student_user.id])
        detail = coordinator_verification_detail(self.student_user.id, self.coordinator, self.db)
        self.assertEqual(detail.semester_results[0].semester_number, 1)

        corrected = review_student_profile(
            self.student_user.id,
            ReviewActionRequest(section="profile", action="correction_requested", reason="Please clarify the project description."),
            self.coordinator, self.db,
        )
        self.assertEqual(corrected.profile_status, "correction_requested")
        self.assertEqual(corrected.academic_status, "pending_review")
        self.assertEqual(corrected.profile_correction_reason, "Please clarify the project description.")

        revised = self._complete_payload(projects="Revised project details")
        save_my_profile(revised, self.student_user, self.db)
        resubmitted = submit_my_profile(self.student_user, self.db)
        self.assertEqual(resubmitted.profile_status, "pending_review")
        self.assertEqual(resubmitted.academic_status, "pending_review")
        self.assertIn("resubmitted", [item.action for item in resubmitted.history])

        for section in ("profile", "academic"):
            approved = review_student_profile(
                self.student_user.id, ReviewActionRequest(section=section, action="approved"),
                self.coordinator, self.db,
            )
        self.assertEqual(approved.profile_status, "approved")
        self.assertEqual(approved.academic_status, "approved")
        actions = list(self.db.scalars(select(ProfileVerificationAction).where(
            ProfileVerificationAction.student_id == self.student.id
        )))
        self.assertEqual(len(actions), 6)

    def test_coordinator_cannot_read_or_review_another_department(self):
        with self.assertRaises(HTTPException) as detail_error:
            coordinator_verification_detail(self.other_student_user.id, self.coordinator, self.db)
        self.assertEqual(detail_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as review_error:
            review_student_profile(self.other_student_user.id,
                                   ReviewActionRequest(section="profile", action="approved"),
                                   self.coordinator, self.db)
        self.assertEqual(review_error.exception.status_code, 404)
        self.assertEqual([item.student_id for item in coordinator_verifications(None, self.coordinator, self.db)], [])

    def test_student_profile_is_derived_from_authenticated_user_and_roles_are_enforced(self):
        own = get_my_profile(self.student_user, self.db)
        self.assertEqual(own.student_id, self.student.id)
        with self.assertRaises(HTTPException) as denied:
            require_roles("student")(self.coordinator)
        self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(ValidationError):
            self._complete_payload(register_number="ATTACK", department_id=str(self.other_department.id))

    def test_backend_validation_rejects_invalid_academics_and_missing_review_reason(self):
        with self.assertRaises(ValidationError):
            self._complete_payload(cgpa="11.0")
        with self.assertRaises(ValidationError):
            self._complete_payload(active_backlogs=2, total_backlogs=1)
        with self.assertRaises(ValidationError):
            ReviewActionRequest(section="academic", action="rejected")
        save_my_profile(self._complete_payload(), self.student_user, self.db)
        submit_my_profile(self.student_user, self.db)
        with self.assertRaises(HTTPException) as conflict:
            submit_my_profile(self.student_user, self.db)
        self.assertEqual(conflict.exception.status_code, 409)

    def test_profile_and_academic_statuses_remain_independent(self):
        save_my_profile(self._complete_payload(), self.student_user, self.db)
        submit_my_profile(self.student_user, self.db)
        for section in ("profile", "academic"):
            reviewed = review_student_profile(self.student_user.id,
                                              ReviewActionRequest(section=section, action="approved"),
                                              self.coordinator, self.db)
        updated = self._complete_payload(cgpa="8.70")
        saved = save_my_profile(updated, self.student_user, self.db)
        self.assertEqual(saved.profile_status, "approved")
        self.assertEqual(saved.academic_status, "not_submitted")
        submitted = submit_my_profile(self.student_user, self.db)
        self.assertEqual(submitted.profile_status, "approved")
        self.assertEqual(submitted.academic_status, "pending_review")

    def test_draft_and_academic_records_persist_after_reopen(self):
        save_my_profile(self._complete_payload(), self.student_user, self.db)
        student_id = self.student.id
        self.db.close(); self.engine.dispose()
        engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'profile-test.db'}")
        event.listen(engine, "connect", _foreign_keys)
        with Session(engine) as reopened:
            profile = reopened.scalar(select(StudentProfile).where(StudentProfile.student_id == student_id))
            academic = reopened.scalar(select(StudentAcademicRecord).where(StudentAcademicRecord.student_id == student_id))
            self.assertEqual(profile.skills, "Python, SQL")
            self.assertEqual(float(academic.cgpa), 8.45)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
