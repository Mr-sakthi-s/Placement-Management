from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.auth.router import router as auth_router
from app.auth.dashboard_router import router as dashboard_router
from app.academics.admin_router import router as academic_admin_router
from app.academics.coordinator_router import router as academic_coordinator_router
from app.onboarding.coordinator_router import router as onboarding_coordinator_router
from app.onboarding.admin_router import router as onboarding_admin_router
from app.invitations.admin_router import router as invitations_admin_router
from app.profiles.router import admin_router as profile_verification_admin_router
from app.profiles.router import coordinator_router as profile_verification_coordinator_router
from app.profiles.router import student_router as student_profile_router
from app.shortlisting.admin_router import router as shortlisting_admin_router
from app.shortlisting.coordinator_router import router as shortlisting_coordinator_router

app = FastAPI(title=settings.app_name, version="0.1.0", description="Centralized college placement workflow API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(academic_admin_router)
app.include_router(academic_coordinator_router)
app.include_router(onboarding_coordinator_router)
app.include_router(onboarding_admin_router)
app.include_router(invitations_admin_router)
app.include_router(student_profile_router)
app.include_router(profile_verification_coordinator_router)
app.include_router(profile_verification_admin_router)
app.include_router(shortlisting_admin_router)
app.include_router(shortlisting_coordinator_router)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "placement-api"}


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"message": "Placement Coordination API", "docs": "/docs"}
