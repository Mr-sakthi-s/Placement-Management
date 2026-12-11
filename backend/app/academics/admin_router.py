from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.database.session import get_db
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.user import User
from app.schemas.academic import (
    AcademicBatchCreate, AcademicBatchPatch, AcademicBatchResponse,
    CoordinatorAssignmentRequest, CoordinatorAssignmentResponse,
    CoordinatorAccountResponse,
    DepartmentCreate, DepartmentPatch, DepartmentResponse,
    StudentAccountResponse, StudentAssociationCreate, StudentAssociationPatch,
    StudentResponse, StudentStatusRequest,
)

router = APIRouter(prefix="/api/v1/admin", tags=["academic management"])
ADMIN = Depends(require_roles("administrator"))


def _commit(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message) from exc


def _get_department(db: Session, department_id: UUID) -> Department:
    department = db.get(Department, department_id)
    if department is None:
        raise HTTPException(status_code=404, detail="Department not found")
    return department


def _get_batch(db: Session, batch_id: UUID) -> AcademicBatch:
    batch = db.get(AcademicBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Academic batch not found")
    return batch


def _department_result(department: Department, student_count: int) -> DepartmentResponse:
    return DepartmentResponse(
        id=department.id, name=department.name, code=department.code,
        is_active=department.is_active, student_count=student_count,
        created_at=department.created_at, updated_at=department.updated_at,
    )


def _batch_result(batch: AcademicBatch, student_count: int) -> AcademicBatchResponse:
    return AcademicBatchResponse(
        id=batch.id, name=batch.name, start_year=batch.start_year, end_year=batch.end_year,
        status=batch.status, student_count=student_count, created_at=batch.created_at,
        updated_at=batch.updated_at, archived_at=batch.archived_at,
    )


def _student_result(row: tuple[Student, User, AcademicBatch, Department]) -> StudentResponse:
    student, user, batch, department = row
    return StudentResponse(
        id=student.id, user_id=user.id, email=user.email, full_name=user.full_name,
        academic_batch_id=batch.id, batch_name=batch.name,
        department_id=department.id, department_name=department.name, department_code=department.code,
        status=student.status, created_at=student.created_at, updated_at=student.updated_at,
    )


def _student_query():
    return (select(Student, User, AcademicBatch, Department)
            .join(User, Student.user_id == User.id)
            .join(AcademicBatch, Student.academic_batch_id == AcademicBatch.id)
            .join(Department, Student.department_id == Department.id))


def _validate_active_assignment(db: Session, department_id: UUID, batch_id: UUID) -> tuple[Department, AcademicBatch]:
    department = _get_department(db, department_id)
    batch = _get_batch(db, batch_id)
    if not department.is_active:
        raise HTTPException(status_code=409, detail="Students can only be assigned to an active department")
    if batch.status != "active":
        raise HTTPException(status_code=409, detail="Students can only be assigned to an active academic batch")
    return department, batch


@router.get("/academic-batches", response_model=list[AcademicBatchResponse], dependencies=[ADMIN])
def list_batches(db: Session = Depends(get_db), batch_status: str | None = Query(default=None, alias="status")):
    query = (select(AcademicBatch, func.count(Student.id))
             .outerjoin(Student, Student.academic_batch_id == AcademicBatch.id)
             .group_by(AcademicBatch.id).order_by(AcademicBatch.start_year.desc(), AcademicBatch.name.asc()))
    if batch_status is not None:
        if batch_status not in {"active", "inactive", "archived"}:
            raise HTTPException(status_code=422, detail="status must be active, inactive, or archived")
        query = query.where(AcademicBatch.status == batch_status)
    return [_batch_result(batch, count) for batch, count in db.execute(query)]


@router.post("/academic-batches", response_model=AcademicBatchResponse, status_code=201, dependencies=[ADMIN])
def create_batch(payload: AcademicBatchCreate, db: Session = Depends(get_db)):
    batch = AcademicBatch(name=payload.name, start_year=payload.start_year, end_year=payload.end_year, status="active")
    db.add(batch)
    _commit(db, "A batch with this name or year range already exists")
    db.refresh(batch)
    return _batch_result(batch, 0)


@router.get("/academic-batches/{batch_id}", response_model=AcademicBatchResponse, dependencies=[ADMIN])
def get_batch(batch_id: UUID, db: Session = Depends(get_db)):
    batch = _get_batch(db, batch_id)
    count = db.scalar(select(func.count(Student.id)).where(Student.academic_batch_id == batch.id)) or 0
    return _batch_result(batch, count)


@router.patch("/academic-batches/{batch_id}", response_model=AcademicBatchResponse, dependencies=[ADMIN])
def update_batch(batch_id: UUID, payload: AcademicBatchPatch, db: Session = Depends(get_db)):
    batch = _get_batch(db, batch_id)
    if batch.status == "archived":
        raise HTTPException(status_code=409, detail="Archived academic batches cannot be edited")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Provide at least one batch field to update")
    start_year = updates.get("start_year", batch.start_year)
    end_year = updates.get("end_year", batch.end_year)
    if start_year >= end_year:
        raise HTTPException(status_code=422, detail="end_year must be later than start_year")
    count = db.scalar(select(func.count(Student.id)).where(Student.academic_batch_id == batch.id)) or 0
    if count:
        raise HTTPException(status_code=409, detail="Batch details cannot change after students are associated; deactivate or archive the batch instead")
    for field, value in updates.items():
        setattr(batch, field, value)
    _commit(db, "A batch with this name or year range already exists")
    db.refresh(batch)
    return _batch_result(batch, count)


def _change_batch_status(batch_id: UUID, new_status: str, db: Session) -> AcademicBatchResponse:
    batch = _get_batch(db, batch_id)
    if batch.status == "archived" and new_status != "archived":
        raise HTTPException(status_code=409, detail="Archived academic batches cannot be reactivated")
    batch.status = new_status
    batch.archived_at = datetime.now(timezone.utc) if new_status == "archived" else None
    _commit(db, "Could not update academic batch status")
    db.refresh(batch)
    count = db.scalar(select(func.count(Student.id)).where(Student.academic_batch_id == batch.id)) or 0
    return _batch_result(batch, count)


@router.post("/academic-batches/{batch_id}/activate", response_model=AcademicBatchResponse, dependencies=[ADMIN])
def activate_batch(batch_id: UUID, db: Session = Depends(get_db)):
    return _change_batch_status(batch_id, "active", db)


@router.post("/academic-batches/{batch_id}/deactivate", response_model=AcademicBatchResponse, dependencies=[ADMIN])
def deactivate_batch(batch_id: UUID, db: Session = Depends(get_db)):
    return _change_batch_status(batch_id, "inactive", db)


@router.post("/academic-batches/{batch_id}/archive", response_model=AcademicBatchResponse, dependencies=[ADMIN])
def archive_batch(batch_id: UUID, db: Session = Depends(get_db)):
    return _change_batch_status(batch_id, "archived", db)


@router.get("/departments", response_model=list[DepartmentResponse], dependencies=[ADMIN])
def list_departments(db: Session = Depends(get_db), active_only: bool = False):
    query = (select(Department, func.count(Student.id))
             .outerjoin(Student, Student.department_id == Department.id)
             .group_by(Department.id).order_by(Department.name.asc()))
    if active_only:
        query = query.where(Department.is_active.is_(True))
    return [_department_result(department, count) for department, count in db.execute(query)]


@router.post("/departments", response_model=DepartmentResponse, status_code=201, dependencies=[ADMIN])
def create_department(payload: DepartmentCreate, db: Session = Depends(get_db)):
    department = Department(name=payload.name, code=payload.code, is_active=True)
    db.add(department)
    _commit(db, "A department with this name or code already exists")
    db.refresh(department)
    return _department_result(department, 0)


@router.patch("/departments/{department_id}", response_model=DepartmentResponse, dependencies=[ADMIN])
def update_department(department_id: UUID, payload: DepartmentPatch, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Provide a department name or code to update")
    for field, value in updates.items():
        setattr(department, field, value)
    _commit(db, "A department with this name or code already exists")
    db.refresh(department)
    count = db.scalar(select(func.count(Student.id)).where(Student.department_id == department.id)) or 0
    return _department_result(department, count)


@router.post("/departments/{department_id}/activate", response_model=DepartmentResponse, dependencies=[ADMIN])
def activate_department(department_id: UUID, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    department.is_active = True
    _commit(db, "Could not activate department")
    db.refresh(department)
    count = db.scalar(select(func.count(Student.id)).where(Student.department_id == department.id)) or 0
    return _department_result(department, count)


@router.post("/departments/{department_id}/deactivate", response_model=DepartmentResponse, dependencies=[ADMIN])
def deactivate_department(department_id: UUID, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    department.is_active = False
    _commit(db, "Could not deactivate department")
    db.refresh(department)
    count = db.scalar(select(func.count(Student.id)).where(Student.department_id == department.id)) or 0
    return _department_result(department, count)


@router.get("/departments/{department_id}/coordinators", response_model=list[CoordinatorAssignmentResponse], dependencies=[ADMIN])
def list_coordinators(department_id: UUID, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    query = (select(CoordinatorDepartmentAssignment, User)
             .join(User, User.id == CoordinatorDepartmentAssignment.coordinator_id)
             .where(CoordinatorDepartmentAssignment.department_id == department.id)
             .order_by(User.full_name.asc()))
    return [CoordinatorAssignmentResponse(
        coordinator_id=user.id, email=user.email, full_name=user.full_name,
        department_id=department.id, department_name=department.name,
        is_active=assignment.is_active, created_at=assignment.created_at,
    ) for assignment, user in db.execute(query)]


@router.post("/departments/{department_id}/coordinators", response_model=CoordinatorAssignmentResponse, status_code=201, dependencies=[ADMIN])
def assign_coordinator(department_id: UUID, payload: CoordinatorAssignmentRequest, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    if not department.is_active:
        raise HTTPException(status_code=409, detail="Coordinators can only be assigned to an active department")
    coordinator = db.get(User, payload.coordinator_id)
    if coordinator is None or coordinator.role != "coordinator" or not coordinator.is_active:
        raise HTTPException(status_code=404, detail="Coordinator account not found")
    assignment = db.scalar(select(CoordinatorDepartmentAssignment).where(
        CoordinatorDepartmentAssignment.coordinator_id == coordinator.id,
        CoordinatorDepartmentAssignment.department_id == department.id,
    ))
    if assignment is None:
        assignment = CoordinatorDepartmentAssignment(coordinator_id=coordinator.id, department_id=department.id, is_active=True)
        db.add(assignment)
    else:
        assignment.is_active = True
    _commit(db, "Coordinator is already assigned to this department")
    db.refresh(assignment)
    return CoordinatorAssignmentResponse(
        coordinator_id=coordinator.id, email=coordinator.email, full_name=coordinator.full_name,
        department_id=department.id, department_name=department.name,
        is_active=assignment.is_active, created_at=assignment.created_at,
    )


@router.get("/coordinator-accounts", response_model=list[CoordinatorAccountResponse], dependencies=[ADMIN])
def list_coordinator_accounts(db: Session = Depends(get_db)):
    query = select(User).where(User.role == "coordinator", User.is_active.is_(True)).order_by(User.full_name.asc())
    return [CoordinatorAccountResponse(id=user.id, email=user.email, full_name=user.full_name)
            for user in db.scalars(query)]


@router.post("/departments/{department_id}/coordinators/{coordinator_id}/deactivate", response_model=CoordinatorAssignmentResponse, dependencies=[ADMIN])
def deactivate_coordinator(department_id: UUID, coordinator_id: UUID, db: Session = Depends(get_db)):
    department = _get_department(db, department_id)
    assignment = db.scalar(select(CoordinatorDepartmentAssignment).where(
        CoordinatorDepartmentAssignment.department_id == department.id,
        CoordinatorDepartmentAssignment.coordinator_id == coordinator_id,
    ))
    if assignment is None:
        raise HTTPException(status_code=404, detail="Coordinator assignment not found")
    assignment.is_active = False
    _commit(db, "Could not deactivate coordinator assignment")
    coordinator = db.get(User, coordinator_id)
    return CoordinatorAssignmentResponse(
        coordinator_id=coordinator.id, email=coordinator.email, full_name=coordinator.full_name,
        department_id=department.id, department_name=department.name,
        is_active=False, created_at=assignment.created_at,
    )


@router.get("/student-accounts/unassigned", response_model=list[StudentAccountResponse], dependencies=[ADMIN])
def list_unassigned_student_accounts(db: Session = Depends(get_db)):
    assigned = select(Student.user_id)
    query = (select(User).where(User.role == "student", ~User.id.in_(assigned))
             .order_by(User.full_name.asc()))
    return [StudentAccountResponse(id=user.id, email=user.email, full_name=user.full_name, assigned=False)
            for user in db.scalars(query)]


@router.get("/students", response_model=list[StudentResponse], dependencies=[ADMIN])
def list_students(db: Session = Depends(get_db), student_status: str | None = Query(default=None, alias="status")):
    query = _student_query().order_by(User.full_name.asc())
    if student_status is not None:
        if student_status not in {"active", "inactive", "archived"}:
            raise HTTPException(status_code=422, detail="status must be active, inactive, or archived")
        query = query.where(Student.status == student_status)
    return [_student_result(row) for row in db.execute(query)]


@router.post("/students", response_model=StudentResponse, status_code=201, dependencies=[ADMIN])
def create_student_association(payload: StudentAssociationCreate, db: Session = Depends(get_db)):
    user = db.get(User, payload.user_id)
    if user is None or user.role != "student":
        raise HTTPException(status_code=404, detail="Student account not found")
    _validate_active_assignment(db, payload.department_id, payload.academic_batch_id)
    if db.scalar(select(Student.id).where(Student.user_id == user.id)):
        raise HTTPException(status_code=409, detail="This student account is already associated")
    student = Student(user_id=user.id, department_id=payload.department_id,
                      academic_batch_id=payload.academic_batch_id, status="active")
    db.add(student)
    _commit(db, "This student account is already associated or a selected reference is invalid")
    db.refresh(student)
    department = db.get(Department, student.department_id)
    batch = db.get(AcademicBatch, student.academic_batch_id)
    return _student_result((student, user, batch, department))


@router.patch("/students/{student_id}", response_model=StudentResponse, dependencies=[ADMIN])
def update_student_association(student_id: UUID, payload: StudentAssociationPatch, db: Session = Depends(get_db)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student record not found")
    if student.status == "archived":
        raise HTTPException(status_code=409, detail="Archived student records cannot be reassigned")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Provide a department or batch association to update")
    department_id = updates.get("department_id", student.department_id)
    batch_id = updates.get("academic_batch_id", student.academic_batch_id)
    _validate_active_assignment(db, department_id, batch_id)
    for field, value in updates.items():
        setattr(student, field, value)
    _commit(db, "Could not update student academic association")
    db.refresh(student)
    return _student_result(db.execute(_student_query().where(Student.id == student.id)).one())


@router.post("/students/{student_id}/status", response_model=StudentResponse, dependencies=[ADMIN])
def change_student_status(student_id: UUID, payload: StudentStatusRequest, db: Session = Depends(get_db)):
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Student record not found")
    if student.status == "archived" and payload.status != "archived":
        raise HTTPException(status_code=409, detail="Archived student records cannot be reactivated")
    student.status = payload.status
    _commit(db, "Could not update student status")
    db.refresh(student)
    return _student_result(db.execute(_student_query().where(Student.id == student.id)).one())


