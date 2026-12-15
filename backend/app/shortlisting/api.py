from decimal import Decimal
import json
from json import JSONDecodeError
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.auth.dependencies import require_roles
from app.core.config import settings
from app.database.session import get_db
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.profile import StudentAcademicRecord, StudentProfile
from app.models.shortlisting import ShortlistResult, ShortlistRun
from app.models.user import User
from app.schemas.shortlisting import (
    ShortlistDecisionUpdateRequest,
    ShortlistExecutionRequest,
    ShortlistResultResponse,
    ShortlistRunResponse,
)
from app.shortlisting.document_parser import parse_document
from app.shortlisting.excel_exporter import XLSX_MEDIA_TYPE, export_shortlist_workbook
from app.shortlisting.ranking_engine import run_shortlisting
from app.shortlisting.student_excel_parser import parse_student_database

_JD_PARSE_OPENAPI = {
    "requestBody": {
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "jd_text": {"type": "string"},
                        "pasted_text": {"type": "string"},
                    },
                },
            },
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "jd_text": {"type": "string"},
                        "file": {"type": "string", "format": "binary"},
                    },
                },
            },
        },
    },
}
_RUN_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": ShortlistExecutionRequest.model_json_schema()},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["payload"],
                    "properties": {
                        "payload": {
                            "type": "string",
                            "description": "JSON-encoded ShortlistExecutionRequest",
                        },
                        "candidate_file": {"type": "string", "format": "binary"},
                    },
                },
            },
        },
    },
}


def _validate(model, payload):
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail=error.errors()) from error


def _decode_form_value(value, key: str):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except JSONDecodeError:
        if key in {"candidate_emails", "candidate_register_numbers"}:
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


async def _form_payload(request: Request) -> tuple[dict, UploadFile | None]:
    try:
        form = await request.form()
    except (ValueError, RuntimeError) as error:
        raise HTTPException(status_code=400, detail="Invalid multipart form data") from error
    upload = form.get("candidate_file") or form.get("file")
    if upload is not None and not isinstance(upload, StarletteUploadFile):
        raise HTTPException(status_code=422, detail="Candidate file must be an uploaded file")
    payload_value = form.get("payload")
    if payload_value is not None:
        try:
            payload = json.loads(str(payload_value))
        except JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="payload must contain valid JSON") from error
        if not isinstance(payload, dict):
            raise HTTPException(status_code=422, detail="payload must be a JSON object")
        return payload, upload
    payload = {}
    for key, value in form.multi_items():
        if key in {"candidate_file", "file"}:
            continue
        payload[key] = _decode_form_value(value, key)
    if isinstance(payload.get("criteria"), str):
        try:
            payload["criteria"] = json.loads(payload["criteria"])
        except JSONDecodeError as error:
            raise HTTPException(status_code=422, detail="criteria must contain valid JSON") from error
    return payload, upload


async def _request_payload(request: Request) -> tuple[dict, UploadFile | None]:
    if request.headers.get("content-type", "").casefold().startswith("application/json"):
        try:
            payload = await request.json()
        except (JSONDecodeError, UnicodeDecodeError) as error:
            raise HTTPException(status_code=400, detail="Request body must contain valid JSON") from error
        if not isinstance(payload, dict):
            raise HTTPException(status_code=422, detail="Request body must be a JSON object")
        return payload, None
    return await _form_payload(request)


def _run_response(db: Session, run: ShortlistRun) -> ShortlistRunResponse:
    results = db.execute(
        select(
            ShortlistResult, Student, User, Department, AcademicBatch,
            StudentProfile, StudentAcademicRecord,
        )
        .join(Student, Student.id == ShortlistResult.student_id)
        .join(User, User.id == Student.user_id)
        .join(Department, Department.id == Student.department_id)
        .join(AcademicBatch, AcademicBatch.id == Student.academic_batch_id)
        .outerjoin(StudentProfile, StudentProfile.student_id == Student.id)
        .outerjoin(StudentAcademicRecord, StudentAcademicRecord.student_id == Student.id)
        .where(ShortlistResult.run_id == run.id)
        .order_by(ShortlistResult.priority_rank.asc().nulls_last(), ShortlistResult.student_id.asc())
    )
    return ShortlistRunResponse(
        id=run.id,
        title=run.title,
        company_name=run.company_name,
        role_title=run.role_title,
        created_by=run.created_by,
        source_type=run.source_type,
        criteria=run.criteria,
        total_evaluated=run.total_evaluated,
        eligible_count=run.eligible_count,
        shortlisted_count=run.shortlisted_count,
        created_at=run.created_at,
        results=[
            _result_response(result, student, account, department, batch, profile, academic)
            for result, student, account, department, batch, profile, academic in results
        ],
    )


def _result_response(
    result: ShortlistResult,
    student: Student | None = None,
    account: User | None = None,
    department: Department | None = None,
    batch: AcademicBatch | None = None,
    profile: StudentProfile | None = None,
    academic: StudentAcademicRecord | None = None,
) -> ShortlistResultResponse:
    return ShortlistResultResponse(
        id=result.id,
        run_id=result.run_id,
        student_id=result.student_id,
        eligible=result.eligible,
        ineligible_reasons=result.ineligible_reasons or [],
        priority_rank=result.priority_rank,
        match_score=result.match_score,
        matched_skills=result.matched_skills or [],
        missing_skills=result.missing_skills or [],
        score_breakdown=result.score_breakdown or {},
        decision=result.decision,
        has_resume=result.has_resume,
        full_name=account.full_name if account else None,
        email=account.email if account else None,
        register_number=student.register_number if student else None,
        department_name=department.name if department else None,
        batch_name=batch.name if batch else None,
        phone=profile.phone if profile else None,
        tenth_percent=academic.tenth_percent if academic else None,
        twelfth_percent=academic.twelfth_percent if academic else None,
        diploma_percent=academic.diploma_percent if academic else None,
        cgpa=academic.cgpa if academic else None,
        active_backlogs=academic.active_backlogs if academic else None,
        total_backlogs=academic.total_backlogs if academic else None,
        is_placed=academic.is_placed if academic else None,
        placed_company=academic.placed_company if academic else None,
    )


def _get_accessible_run(db: Session, run_id: UUID, user: User) -> ShortlistRun:
    run = db.get(ShortlistRun, run_id)
    if run is None or (user.role == "coordinator" and run.created_by != user.id):
        raise HTTPException(status_code=404, detail="Shortlist run not found")
    if user.role == "coordinator":
        assignments = set(db.scalars(
            select(CoordinatorDepartmentAssignment.department_id).where(
                CoordinatorDepartmentAssignment.coordinator_id == user.id,
                CoordinatorDepartmentAssignment.is_active.is_(True),
            )
        ))
        result_departments = set(db.scalars(
            select(Student.department_id)
            .join(ShortlistResult, ShortlistResult.student_id == Student.id)
            .where(ShortlistResult.run_id == run.id)
        ))
        if not result_departments.issubset(assignments):
            raise HTTPException(status_code=404, detail="Shortlist run not found")
    return run


def build_shortlisting_router(role: str) -> APIRouter:
    role_title = "admin" if role == "administrator" else "coordinator"
    router = APIRouter(
        prefix=f"/api/v1/{role_title}/shortlists",
        tags=[f"shortlisting - {role_title}"],
    )
    role_dependency = Depends(require_roles(role))

    @router.post(
        "/parse-jd",
        summary="Parse a job description",
        dependencies=[role_dependency],
        openapi_extra=_JD_PARSE_OPENAPI,
    )
    async def parse_jd(
        request: Request,
    ):
        upload = None
        pasted_text = None
        content = b""
        filename = ""
        if request.headers.get("content-type", "").casefold().startswith("application/json"):
            try:
                payload = await request.json()
            except (JSONDecodeError, UnicodeDecodeError) as error:
                raise HTTPException(status_code=400, detail="Request body must contain valid JSON") from error
            if not isinstance(payload, dict):
                raise HTTPException(status_code=422, detail="Request body must be a JSON object")
            pasted_text = payload.get("jd_text") or payload.get("pasted_text")
        else:
            try:
                form = await request.form()
            except (ValueError, RuntimeError) as error:
                raise HTTPException(status_code=400, detail="Invalid multipart form data") from error
            pasted_text = form.get("jd_text") or form.get("pasted_text")
            upload = form.get("file")
            if upload is not None and not isinstance(upload, StarletteUploadFile):
                raise HTTPException(status_code=422, detail="JD file must be an uploaded file")
        if upload:
            maximum_bytes = settings.max_upload_mb * 1024 * 1024
            content = await upload.read(maximum_bytes + 1)
            await upload.close()
            if len(content) > maximum_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Document exceeds the {settings.max_upload_mb} MB upload limit",
                )
            filename = upload.filename or ""
        elif not pasted_text or not str(pasted_text).strip():
            raise HTTPException(status_code=422, detail="Provide JD text or upload a supported JD document")
        try:
            return parse_document(
                content, filename, str(pasted_text) if pasted_text is not None else None,
                settings.max_upload_mb,
            ).to_dict()
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @router.post(
        "/run",
        response_model=ShortlistRunResponse,
        status_code=201,
        summary="Run shortlist eligibility and ranking",
        openapi_extra=_RUN_OPENAPI,
    )
    async def create_run(
        request: Request,
        user: User = role_dependency,
        db: Session = Depends(get_db),
    ):
        raw_payload, candidate_file = await _request_payload(request)
        payload = _validate(ShortlistExecutionRequest, raw_payload)
        candidate_pairs: list[tuple[str | None, str | None]] = []
        if candidate_file:
            maximum_bytes = settings.max_upload_mb * 1024 * 1024
            content = await candidate_file.read(maximum_bytes + 1)
            await candidate_file.close()
            if len(content) > maximum_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Workbook exceeds the {settings.max_upload_mb} MB upload limit",
                )
            try:
                candidate_rows = parse_student_database(
                    content, candidate_file.filename or "student_database.xlsx", settings.max_upload_mb
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            candidate_pairs = [
                (row.email_normalized, row.register_number_normalized)
                for row in candidate_rows
                if row.email_normalized or row.register_number_normalized
            ]
            if not candidate_pairs:
                raise HTTPException(
                    status_code=422,
                    detail="Candidate workbook contains no email addresses or register numbers",
                )
        criteria = {
            key: float(value) if isinstance(value, Decimal) else value
            for key, value in payload.criteria.model_dump(exclude_none=True).items()
        }
        source_type = "excel" if candidate_file and payload.source_type == "manual" else payload.source_type
        try:
            run = run_shortlisting(
                db,
                creator=user,
                title=payload.title.strip(),
                company_name=payload.company_name.strip(),
                role_title=payload.role_title.strip(),
                source_type=source_type,
                criteria=criteria,
                candidate_emails=payload.candidate_emails,
                candidate_register_numbers=payload.candidate_register_numbers,
                candidate_pairs=candidate_pairs,
            )
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(status_code=409, detail="Could not save this shortlist run") from error
        return _run_response(db, run)

    @router.get("", response_model=list[ShortlistRunResponse])
    def list_runs(user: User = role_dependency, db: Session = Depends(get_db)):
        query = select(ShortlistRun).order_by(ShortlistRun.created_at.desc()).limit(500)
        if user.role == "coordinator":
            query = query.where(ShortlistRun.created_by == user.id)
        return [_run_response(db, run) for run in db.scalars(query)]

    @router.get("/{run_id}", response_model=ShortlistRunResponse)
    def get_run(
        run_id: UUID,
        user: User = role_dependency,
        db: Session = Depends(get_db),
    ):
        return _run_response(db, _get_accessible_run(db, run_id, user))

    @router.patch("/{run_id}/results/{student_id}", response_model=ShortlistResultResponse)
    def update_result(
        run_id: UUID,
        student_id: UUID,
        payload: ShortlistDecisionUpdateRequest,
        user: User = role_dependency,
        db: Session = Depends(get_db),
    ):
        run = _get_accessible_run(db, run_id, user)
        result = db.scalar(select(ShortlistResult).where(
            ShortlistResult.run_id == run.id,
            ShortlistResult.student_id == student_id,
        ).with_for_update())
        if result is None:
            raise HTTPException(status_code=404, detail="Shortlist result not found")
        if not result.eligible and payload.decision != "rejected":
            raise HTTPException(status_code=409, detail="Ineligible students cannot be shortlisted or waitlisted")
        result.decision = payload.decision
        db.flush()
        run.shortlisted_count = db.scalar(
            select(func.count(ShortlistResult.id)).where(
                ShortlistResult.run_id == run.id,
                ShortlistResult.eligible.is_(True),
                ShortlistResult.decision == "shortlisted",
            )
        ) or 0
        db.commit()
        response_run = _run_response(db, run)
        return next(item for item in response_run.results if item.student_id == student_id)

    @router.get("/{run_id}/export.xlsx")
    def export_run(
        run_id: UUID,
        user: User = role_dependency,
        db: Session = Depends(get_db),
    ):
        run = _get_accessible_run(db, run_id, user)
        try:
            workbook = export_shortlist_workbook(db, run.id)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        filename = f"shortlist_{run.id}.xlsx"
        return StreamingResponse(
            iter([workbook]),
            media_type=XLSX_MEDIA_TYPE,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return router
