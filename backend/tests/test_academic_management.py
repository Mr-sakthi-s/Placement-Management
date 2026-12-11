import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.academics import admin_router, coordinator_router
from app.auth.dependencies import require_roles
from app.database.base import Base
from app.models.academic import AcademicBatch, Department, Student
from app.models.user import User
from app.schemas.academic import (
    AcademicBatchCreate, AcademicBatchPatch, CoordinatorAssignmentRequest,
    DepartmentCreate, DepartmentPatch, StudentAssociationCreate, StudentAssociationPatch, StudentStatusRequest,
)


@compiles(UUID, "sqlite")
def compile_postgres_uuid_for_sqlite(type_, compiler, **kwargs):
    # The production schema uses PostgreSQL UUID. This compiler lets the domain
    # handlers and constraints run against SQLite for isolated unit tests.
    return "CHAR(36)"


def _enable_foreign_keys(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")


class AcademicManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "academic-test.db"
        self.engine = create_engine(f"sqlite:///{self.database_path}")
        event.listen(self.engine, "connect", _enable_foreign_keys)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = self._user("admin@test.invalid", "administrator")
        self.coordinator = self._user("coordinator@test.invalid", "coordinator")
        self.student_user = self._user("student@test.invalid", "student")
        self.department = admin_router.create_department(DepartmentCreate(name="Computer Science", code="cse"), self.db)
        self.batch = admin_router.create_batch(AcademicBatchCreate(name="Class of 2027", start_year=2023, end_year=2027), self.db)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def _user(self, email, role):
        user = User(email=email, full_name=role.title(), password_hash="test-hash", role=role,
                    is_active=True, must_change_password=False)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def _student(self, user, department, batch):
        result = admin_router.create_student_association(
            StudentAssociationCreate(user_id=user.id, department_id=department.id, academic_batch_id=batch.id),
            self.db,
        )
        return self.db.get(Student, result.id)

    def test_batch_validation_duplicate_and_edit(self):
        with self.assertRaises(ValueError):
            AcademicBatchCreate(name="Invalid range", start_year=2027, end_year=2023)
        with self.assertRaises(HTTPException) as duplicate_name:
            admin_router.create_batch(AcademicBatchCreate(name="class of 2027", start_year=2024, end_year=2028), self.db)
        self.assertEqual(duplicate_name.exception.status_code, 409)
        with self.assertRaises(HTTPException) as duplicate_range:
            admin_router.create_batch(AcademicBatchCreate(name="Other name", start_year=2023, end_year=2027), self.db)
        self.assertEqual(duplicate_range.exception.status_code, 409)
        updated = admin_router.update_batch(self.batch.id, AcademicBatchPatch(name="Renamed batch"), self.db)
        self.assertEqual(updated.name, "Renamed batch")

    def test_batch_status_and_archive_preserve_student_history(self):
        student = self._student(self.student_user, self.department, self.batch)
        deactivated = admin_router.deactivate_batch(self.batch.id, self.db)
        self.assertEqual(deactivated.status, "inactive")
        with self.assertRaises(HTTPException) as edit_range:
            admin_router.update_batch(self.batch.id, AcademicBatchPatch(end_year=2028), self.db)
        self.assertEqual(edit_range.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            admin_router.create_student_association(
                StudentAssociationCreate(user_id=self._user("another@test.invalid", "student").id,
                                        department_id=self.department.id, academic_batch_id=self.batch.id), self.db)
        activated = admin_router.activate_batch(self.batch.id, self.db)
        self.assertEqual(activated.status, "active")
        admin_router.deactivate_batch(self.batch.id, self.db)
        archived = admin_router.archive_batch(self.batch.id, self.db)
        self.assertEqual(archived.status, "archived")
        self.assertEqual(archived.student_count, 1)
        with self.assertRaises(HTTPException):
            admin_router.activate_batch(self.batch.id, self.db)
        self.assertIsNotNone(self.db.get(Student, student.id))

    def test_department_uniqueness_and_student_counts(self):
        with self.assertRaises(HTTPException) as duplicate:
            admin_router.create_department(DepartmentCreate(name="computer science", code="CSX"), self.db)
        self.assertEqual(duplicate.exception.status_code, 409)
        self._student(self.student_user, self.department, self.batch)
        departments = admin_router.list_departments(self.db)
        batches = admin_router.list_batches(self.db, None)
        self.assertEqual(departments[0].student_count, 1)
        self.assertEqual(batches[0].student_count, 1)
        renamed = admin_router.update_department(self.department.id, DepartmentPatch(code="CS"), self.db)
        self.assertEqual(renamed.code, "CS")

    def test_invalid_association_and_duplicate_student_are_rejected(self):
        with self.assertRaises(HTTPException) as invalid_department:
            admin_router.create_student_association(
                StudentAssociationCreate(user_id=self.student_user.id, department_id=uuid4(), academic_batch_id=self.batch.id),
                self.db)
        self.assertEqual(invalid_department.exception.status_code, 404)
        self._student(self.student_user, self.department, self.batch)
        with self.assertRaises(HTTPException) as duplicate_student:
            admin_router.create_student_association(
                StudentAssociationCreate(user_id=self.student_user.id, department_id=self.department.id, academic_batch_id=self.batch.id),
                self.db)
        self.assertEqual(duplicate_student.exception.status_code, 409)

    def test_department_and_student_status_changes_retain_associations(self):
        student = self._student(self.student_user, self.department, self.batch)
        inactive = admin_router.deactivate_department(self.department.id, self.db)
        self.assertFalse(inactive.is_active)
        with self.assertRaises(HTTPException) as inactive_department:
            admin_router.update_student_association(
                student.id, StudentAssociationPatch(department_id=self.department.id), self.db,
            )
        self.assertEqual(inactive_department.exception.status_code, 409)
        admin_router.activate_department(self.department.id, self.db)
        archived = admin_router.change_student_status(
            student.id, StudentStatusRequest(status="archived"), self.db
        )
        self.assertEqual(archived.status, "archived")
        self.assertEqual(archived.department_id, self.department.id)
        self.assertEqual(archived.academic_batch_id, self.batch.id)
        with self.assertRaises(HTTPException):
            admin_router.change_student_status(
                student.id, StudentStatusRequest(status="active"), self.db
            )

    def test_coordinator_scope_is_enforced_and_assignments_are_revocable(self):
        other_department = admin_router.create_department(DepartmentCreate(name="Mechanical", code="ME"), self.db)
        self._student(self.student_user, self.department, self.batch)
        other_student_user = self._user("other-student@test.invalid", "student")
        other_student = self._student(other_student_user, other_department, self.batch)
        admin_router.assign_coordinator(self.department.id, CoordinatorAssignmentRequest(coordinator_id=self.coordinator.id), self.db)
        departments = coordinator_router.assigned_departments(self.coordinator, self.db)
        self.assertEqual([row["id"] for row in departments], [self.department.id])
        scoped = coordinator_router.department_students(None, None, self.coordinator, self.db)
        self.assertEqual(len(scoped), 1)
        self.assertEqual(scoped[0].department_id, self.department.id)
        with self.assertRaises(HTTPException) as forbidden:
            coordinator_router.department_students(other_department.id, None, self.coordinator, self.db)
        self.assertEqual(forbidden.exception.status_code, 403)
        admin_router.deactivate_coordinator(self.department.id, self.coordinator.id, self.db)
        self.assertEqual(coordinator_router.assigned_departments(self.coordinator, self.db), [])
        self.assertIsNotNone(self.db.get(Student, other_student.id))

    def test_backend_role_guards_reject_cross_role_access(self):
        with self.assertRaises(HTTPException) as admin_denied:
            require_roles("administrator")(self.coordinator)
        self.assertEqual(admin_denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as coordinator_denied:
            require_roles("coordinator")(self.admin)
        self.assertEqual(coordinator_denied.exception.status_code, 403)

    def test_admin_api_routes_have_server_side_administrator_guard(self):
        route = next(route for route in admin_router.router.routes
                     if getattr(route, "path", None) == "/api/v1/admin/academic-batches"
                     and "POST" in getattr(route, "methods", set()))
        guard = route.dependant.dependencies[0].call
        with self.assertRaises(HTTPException) as denied:
            guard(self.coordinator)
        self.assertEqual(denied.exception.status_code, 403)

    def test_associations_persist_after_database_reopen(self):
        student = self._student(self.student_user, self.department, self.batch)
        student_id = student.id
        self.db.close()
        self.engine.dispose()
        reopened_engine = create_engine(f"sqlite:///{self.database_path}")
        event.listen(reopened_engine, "connect", _enable_foreign_keys)
        with Session(reopened_engine) as reopened:
            saved = reopened.scalar(select(Student).where(Student.id == student_id))
            self.assertIsNotNone(saved)
            self.assertEqual(saved.academic_batch_id, self.batch.id)
            self.assertEqual(saved.department_id, self.department.id)
        reopened_engine.dispose()


if __name__ == "__main__":
    unittest.main()
