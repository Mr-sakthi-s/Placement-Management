from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.database.session import get_db
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.user import User
from app.schemas.academic import StudentResponse

router = APIRouter(prefix="/api/v1/coordinator", tags=["coordinator department scope"])


def _student_result(row) -> StudentResponse:
    student, user, batch, department = row
    return StudentResponse(
        id=student.id, user_id=user.id, email=user.email, full_name=user.full_name,
        academic_batch_id=batch.id, batch_name=batch.name,
        department_id=department.id, department_name=department.name, department_code=department.code,
        status=student.status, created_at=student.created_at, updated_at=student.updated_at,
    )


@router.get("/departments", dependencies=[Depends(require_roles("coordinator"))])
def assigned_departments(user: User = Depends(require_roles("coordinator")), db: Session = Depends(get_db)):
    query = (select(Department.id, Department.name, Department.code, Department.is_active)
             .join(CoordinatorDepartmentAssignment,
                   CoordinatorDepartmentAssignment.department_id == Department.id)
             .where(CoordinatorDepartmentAssignment.coordinator_id == user.id,
                    CoordinatorDepartmentAssignment.is_active.is_(True))
             .order_by(Department.name.asc()))
    return [
        {"id": department_id, "name": name, "code": code, "is_active": is_active}
        for department_id, name, code, is_active in db.execute(query)
    ]


@router.get("/students", response_model=list[StudentResponse], dependencies=[Depends(require_roles("coordinator"))])
def department_students(
    department_id: UUID | None = None,
    student_status: str | None = Query(default=None, alias="status"),
    user: User = Depends(require_roles("coordinator")),
    db: Session = Depends(get_db),
):
    department_ids = list(db.scalars(select(CoordinatorDepartmentAssignment.department_id).where(
        CoordinatorDepartmentAssignment.coordinator_id == user.id,
        CoordinatorDepartmentAssignment.is_active.is_(True),
    )))
    if department_id is not None and department_id not in department_ids:
        raise HTTPException(status_code=403, detail="This department is not assigned to your coordinator account")
    if not department_ids:
        return []
    if student_status is not None and student_status not in {"active", "inactive", "archived"}:
        raise HTTPException(status_code=422, detail="status must be active, inactive, or archived")
    query = (select(Student, User, AcademicBatch, Department)
             .join(User, Student.user_id == User.id)
             .join(AcademicBatch, Student.academic_batch_id == AcademicBatch.id)
             .join(Department, Student.department_id == Department.id)
             .where(Student.department_id == department_id if department_id else Student.department_id.in_(department_ids))
             .order_by(User.full_name.asc()))
    if student_status is not None:
        query = query.where(Student.status == student_status)
    return [_student_result(row) for row in db.execute(query)]

