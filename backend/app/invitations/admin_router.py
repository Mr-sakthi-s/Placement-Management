from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.database.session import get_db
from app.invitations.service import history, issue_one, list_eligible, retry_one
from app.schemas.invitations import (
    InvitationEligibleStudent, InvitationHistoryResponse, InvitationIssueRequest,
    InvitationResult, InvitationRetryRequest,
)

router = APIRouter(prefix="/api/v1/admin/invitations", tags=["student invitations"])
ADMIN = Depends(require_roles("administrator"))
VALID_STATUSES = {
    "approved_not_invited", "pending", "sent", "previewed", "failed", "activated",
    "account_exists", "academic_record_inactive",
}


@router.get("/eligible", response_model=list[InvitationEligibleStudent], dependencies=[ADMIN])
def eligible_students(
    department_id: UUID | None = None,
    batch_id: UUID | None = None,
    search: str | None = Query(default=None, max_length=254),
    invitation_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    if invitation_status and invitation_status not in VALID_STATUSES:
        raise HTTPException(status_code=422, detail="Unknown invitation status")
    return list_eligible(db, department_id=department_id, batch_id=batch_id,
                         search=search, status_filter=invitation_status)


@router.post("", response_model=list[InvitationResult], dependencies=[ADMIN])
def issue_invitations(payload: InvitationIssueRequest, db: Session = Depends(get_db)):
    return [issue_one(db, row_id) for row_id in payload.onboarding_row_ids]


@router.post("/{invitation_id}/retry", response_model=InvitationResult, dependencies=[ADMIN])
def retry_invitation(invitation_id: UUID, payload: InvitationRetryRequest,
                     db: Session = Depends(get_db)):
    return retry_one(db, invitation_id, regenerate_password=payload.regenerate_password)


@router.get("/{invitation_id}/history", response_model=InvitationHistoryResponse, dependencies=[ADMIN])
def invitation_history(invitation_id: UUID, db: Session = Depends(get_db)):
    result = history(db, invitation_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Invitation was not found")
    return result
