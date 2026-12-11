from io import BytesIO
import asyncio
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from fastapi import UploadFile
from openpyxl import Workbook
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.onboarding import StudentOnboardingRow, StudentOnboardingSubmission
from app.models.user import User
from app.onboarding import admin_router, coordinator_router
from app.onboarding.excel import parse_workbook
from app.schemas.onboarding import OnboardingReviewRequest


@compiles(UUID, "sqlite")
def compile_postgres_uuid_for_sqlite(type_, compiler, **kwargs):
    return "CHAR(36)"


def _foreign_keys(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")


def _workbook(rows, headers=("Student Email", "Register Number", "Student Name")):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        path = Path(self.temp_dir.name) / "onboarding.db"
        self.engine = create_engine(f"sqlite:///{path}")
        event.listen(self.engine, "connect", _foreign_keys)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = self._user("admin@test.invalid", "administrator")
        self.coordinator = self._user("coordinator@test.invalid", "coordinator")
        self.department = Department(name="Computing", code="CSE", is_active=True)
        self.batch = AcademicBatch(name="2024-2028", start_year=2024, end_year=2028, status="active")
        self.db.add_all([self.department, self.batch]); self.db.commit()
        self.db.refresh(self.department); self.db.refresh(self.batch)
        self.db.add(CoordinatorDepartmentAssignment(coordinator_id=self.coordinator.id,
                                                    department_id=self.department.id, is_active=True))
        self.db.commit()

    def tearDown(self):
        self.db.close(); self.engine.dispose(); self.temp_dir.cleanup()

    def _user(self, email, role):
        value = User(email=email, full_name=role.title(), password_hash="test-hash", role=role,
                     is_active=True, must_change_password=False)
        self.db.add(value); self.db.commit(); self.db.refresh(value)
        return value

    def _submission(self, rows, status="submitted"):
        value = StudentOnboardingSubmission(
            coordinator_id=self.coordinator.id, department_id=self.department.id,
            academic_batch_id=self.batch.id, original_filename="students.xlsx", file_size_bytes=100,
            status=status, total_rows=len(rows), valid_rows=len(rows), invalid_rows=0, duplicate_rows=0,
        )
        self.db.add(value); self.db.flush()
        for index, (email, register) in enumerate(rows, start=2):
            self.db.add(StudentOnboardingRow(
                submission_id=value.id, row_number=index, email_raw=email, email_normalized=email.casefold(),
                register_number_raw=register, register_number_normalized=register.casefold() if register else None,
                student_name=f"Student {index}", validation_status="valid", validation_errors=[], is_approved=False,
            ))
        self.db.commit(); self.db.refresh(value)
        return value

    def test_xlsx_validates_duplicates_casefold_and_keeps_invalid_rows(self):
        data = _workbook([
            ("  One@Example.com ", " reg-01 ", "One Student"),
            ("one@example.com", "REG-02", "Duplicate email"),
            ("not-an-email", "REG-03", "Invalid"),
        ])
        rows = parse_workbook(data, "students.xlsx", self.db)
        self.assertEqual([r.row_number for r in rows], [2, 3, 4])
        self.assertEqual(rows[0].email_normalized, "one@example.com")
        self.assertEqual(rows[1].validation_status, "duplicate")
        self.assertEqual(rows[2].validation_status, "invalid")
        self.assertIn("duplicate_email_in_file", {e["code"] for e in rows[1].validation_errors})

    def test_duplicate_register_numbers_and_database_conflicts_are_reported(self):
        data = _workbook([
            ("one@example.com", " reg-01 ", "One"),
            ("two@example.com", "REG-01", "Two"),
        ])
        rows = parse_workbook(data, "students.xlsx", self.db)
        self.assertEqual(rows[1].validation_status, "duplicate")
        self.assertIn("duplicate_register_number_in_file", {e["code"] for e in rows[1].validation_errors})
        existing = self._user("existing@example.com", "student")
        self.db.add(Student(user_id=existing.id, department_id=self.department.id,
                            academic_batch_id=self.batch.id, register_number="REG-02", status="active"))
        self.db.commit()
        conflict_rows = parse_workbook(_workbook([("existing@example.com", "reg-02", "Existing")]),
                                       "students.xlsx", self.db)
        self.assertEqual(conflict_rows[0].validation_status, "duplicate")
        self.assertEqual({e["code"] for e in conflict_rows[0].validation_errors},
                         {"already_registered_email", "register_number_exists"})
        changed_since_upload = self._submission([("existing@example.com", "REG-02")])
        admin_detail = admin_router.get_submission(changed_since_upload.id, self.db)
        self.assertEqual(admin_detail.rows[0].validation_status, "duplicate")
        self.assertEqual(admin_detail.duplicate_rows, 1)

    def test_workbook_rejects_wrong_type_missing_header_and_formula(self):
        with self.assertRaises(HTTPException):
            parse_workbook(b"", "students.xlsx", self.db)
        with self.assertRaises(HTTPException):
            parse_workbook(b"PKnot-a-zip", "students.xlsx", self.db)
        with self.assertRaises(HTTPException) as suffix:
            parse_workbook(b"PK", "students.xls", self.db)
        self.assertEqual(suffix.exception.status_code, 415)
        with self.assertRaises(HTTPException):
            parse_workbook(_workbook([("x@example.invalid",)], headers=("Email",)), "students.xlsx", self.db)
        data = _workbook([("=1+1", "R-1", "Formula")])
        rows = parse_workbook(data, "students.xlsx", self.db)
        self.assertEqual(rows[0].validation_status, "invalid")
        self.assertIn("formula_not_allowed", {e["code"] for e in rows[0].validation_errors})

    def test_approval_consolidates_rows_without_creating_accounts_or_students(self):
        submission = self._submission([("one@example.invalid", "REG-01"), ("two@example.invalid", "REG-02")])
        before_users = self.db.scalar(select(func.count(User.id)))
        before_students = self.db.scalar(select(func.count(Student.id)))
        result = admin_router.approve_submission(submission.id, self.db)
        self.assertEqual(result.status, "approved")
        self.assertTrue(all(row.is_approved for row in result.rows))
        self.assertEqual(self.db.scalar(select(func.count(User.id))), before_users)
        self.assertEqual(self.db.scalar(select(func.count(Student.id))), before_students)
        self.assertEqual(len(admin_router.consolidated_records(None, None, self.db)), 2)

    def test_approval_rechecks_open_cross_submission_duplicates(self):
        first = self._submission([("same@example.invalid", "REG-01")])
        second = self._submission([("same@example.invalid", "REG-02")])
        with self.assertRaises(HTTPException) as conflict:
            admin_router.approve_submission(first.id, self.db)
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(self.db.get(StudentOnboardingSubmission, first.id).status, "submitted")
        # Rejection/correction requests require a substantive reason and preserve source rows.
        admin_router.request_changes(second.id, OnboardingReviewRequest(reason="Email duplicates another file"), self.db)
        self.assertEqual(self.db.get(StudentOnboardingSubmission, second.id).status, "changes_requested")
        self.assertEqual(self.db.scalar(select(func.count(StudentOnboardingRow.id)).where(
            StudentOnboardingRow.submission_id == second.id)), 1)

    def test_coordinator_upload_uses_assigned_department_and_rejects_invalid_batch(self):
        data = _workbook([("new@example.com", "REG-09", "New Student")])
        upload = UploadFile(file=BytesIO(data), filename="class list.xlsx")
        detail = asyncio.run(coordinator_router.upload_submission(
            file=upload, academic_batch_id=self.batch.id, supersedes_submission_id=None,
            user=self.coordinator, db=self.db,
        ))
        self.assertEqual(detail.department_id, self.department.id)
        self.assertEqual(detail.batch_name, self.batch.name)
        self.assertEqual(detail.status, "draft")
        self.assertEqual(detail.rows[0].email, "new@example.com")
        invalid_upload = UploadFile(file=BytesIO(data), filename="class list.xlsx")
        with self.assertRaises(HTTPException) as bad_batch:
            asyncio.run(coordinator_router.upload_submission(
                file=invalid_upload, academic_batch_id=uuid4(), supersedes_submission_id=None,
                user=self.coordinator, db=self.db,
            ))
        self.assertEqual(bad_batch.exception.status_code, 422)
        submitted = coordinator_router.submit_for_review(detail.id, self.coordinator, self.db)
        self.assertEqual(submitted.status, "submitted")
        admin_list = admin_router.list_submissions(None, self.department.id, self.batch.id, self.db)
        self.assertEqual([item.id for item in admin_list], [detail.id])
        reviewed = admin_router.begin_review(detail.id, self.db)
        self.assertEqual(reviewed.status, "under_review")
        approved = admin_router.approve_submission(detail.id, self.db)
        self.assertEqual(approved.status, "approved")
        self.assertEqual(len(admin_router.consolidated_records(self.department.id, self.batch.id, self.db)), 1)

    def test_coordinator_routes_have_coordinator_role_guard(self):
        route = next(route for route in coordinator_router.router.routes
                     if getattr(route, "path", None) == "/api/v1/coordinator/onboarding/submissions"
                     and "POST" in getattr(route, "methods", set()))
        guard = next(dep.call for dep in route.dependant.dependencies if getattr(dep.call, "__name__", "") == "role_guard")
        with self.assertRaises(HTTPException) as denied:
            guard(self.admin)
        self.assertEqual(denied.exception.status_code, 403)

    def test_approved_submission_cannot_be_approved_twice(self):
        submission = self._submission([("one@example.com", "REG-01")])
        admin_router.approve_submission(submission.id, self.db)
        with self.assertRaises(HTTPException) as repeated:
            admin_router.approve_submission(submission.id, self.db)
        self.assertEqual(repeated.exception.status_code, 409)

    def test_submission_persists_after_reopen_and_approval_rolls_back_atomically(self):
        submission = self._submission([("one@example.com", "REG-01")])
        self.db.close()
        self.db = Session(self.engine, expire_on_commit=False)
        persisted = self.db.get(StudentOnboardingSubmission, submission.id)
        self.assertIsNotNone(persisted)
        self.assertEqual(len(list(self.db.scalars(select(StudentOnboardingRow).where(
            StudentOnboardingRow.submission_id == submission.id)))), 1)

        def fail_on_flush(session, flush_context, instances):
            raise IntegrityError("test forced approval failure", {}, RuntimeError("forced"))

        event.listen(self.db, "before_flush", fail_on_flush)
        try:
            with self.assertRaises(HTTPException) as failed:
                admin_router.approve_submission(submission.id, self.db)
            self.assertEqual(failed.exception.status_code, 409)
        finally:
            event.remove(self.db, "before_flush", fail_on_flush)
        rolled_back = self.db.get(StudentOnboardingSubmission, submission.id)
        row = self.db.scalar(select(StudentOnboardingRow).where(
            StudentOnboardingRow.submission_id == submission.id))
        self.assertEqual(rolled_back.status, "submitted")
        self.assertFalse(row.is_approved)


if __name__ == "__main__":
    unittest.main()
