from fastapi import APIRouter, Depends

from app.auth.dependencies import require_roles
from app.models.user import User

router = APIRouter(prefix="/api/v1", tags=["role dashboards"])


@router.get("/student/dashboard")
def student_dashboard(user: User = Depends(require_roles("student"))) -> dict[str, str | bool]:
    return {"role": user.role, "data_available": False,
            "message": "Student profile, drives, attendance, and notification APIs are not implemented yet."}


@router.get("/coordinator/dashboard")
def coordinator_dashboard(user: User = Depends(require_roles("coordinator"))) -> dict[str, str | bool]:
    return {"role": user.role, "data_available": False,
            "message": "Department assignments, verification tasks, and drive APIs are not implemented yet."}


@router.get("/administrator/dashboard")
def administrator_dashboard(user: User = Depends(require_roles("administrator"))) -> dict[str, str | bool]:
    return {"role": user.role, "data_available": False,
            "message": "Student, company, drive, and placement workflow APIs are not implemented yet."}
