from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.security import create_access_token, hash_password, verify_password
from app.core.config import settings
from app.database.session import get_db
from app.models.user import User
from app.models.invitation import StudentInvitation
from app.schemas.auth import ChangePasswordRequest, LoginRequest, MessageResponse, TokenResponse, UserResponse

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect",
                            headers={"WWW-Authenticate": "Bearer"})
    return TokenResponse(access_token=create_access_token(user.id), expires_in=settings.jwt_expire_minutes * 60, user=user)


@router.get("/me", response_model=UserResponse)
def current_user(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/change-password", response_model=UserResponse)
def change_password(payload: ChangePasswordRequest, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)) -> User:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a different new password")
    was_temporary_password = user.must_change_password
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    if user.role == "student" and was_temporary_password:
        invitation = db.scalar(select(StudentInvitation).where(StudentInvitation.user_id == user.id))
        if invitation is not None:
            invitation.activated_at = datetime.now(timezone.utc)
            invitation.credential_ciphertext = None
            db.add(invitation)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/logout", response_model=MessageResponse)
def logout() -> MessageResponse:
    return MessageResponse(message="Signed out. Remove the access token from this device.")
