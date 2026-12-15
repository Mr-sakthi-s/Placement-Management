import re
from decimal import Decimal
from typing import Any
from uuid import UUID

from rapidfuzz import fuzz
from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session

from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.profile import StudentAcademicRecord, StudentProfile
from app.models.shortlisting import ShortlistResult, ShortlistRun, StudentResume
from app.models.user import User


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalized(value: str | None) -> str:
    return " ".join((value or "").casefold().split())


def _identity_filter(
    email_values: list[str] | None,
    register_values: list[str] | None,
    candidate_pairs: list[tuple[str | None, str | None]] | None,
):
    conditions = []
    emails = {_normalized(value) for value in (email_values or []) if _normalized(value)}
    registers = {_normalized(value) for value in (register_values or []) if _normalized(value)}
    if emails:
        conditions.append(func.lower(func.trim(User.email)).in_(emails))
    if registers:
        conditions.append(func.lower(func.trim(Student.register_number)).in_(registers))
    for email, register_number in candidate_pairs or []:
        email = _normalized(email)
        register_number = _normalized(register_number)
        if email and register_number:
            conditions.append(or_(
                func.lower(func.trim(User.email)) == email,
                func.lower(func.trim(Student.register_number)) == register_number,
            ))
        elif email:
            conditions.append(func.lower(func.trim(User.email)) == email)
        elif register_number:
            conditions.append(func.lower(func.trim(Student.register_number)) == register_number)
    return or_(*conditions) if conditions else None


def _allowed_value(value: str, allowed: list[str]) -> bool:
    return _normalized(value) in {_normalized(item) for item in allowed}


def _eligibility_reasons(
    student: Student,
    department: Department,
    batch: AcademicBatch,
    profile: StudentProfile | None,
    academic: StudentAcademicRecord | None,
    criteria: dict[str, Any],
    assigned_department_ids: set[UUID] | None,
) -> list[str]:
    reasons: list[str] = []
    if assigned_department_ids is not None and student.department_id not in assigned_department_ids:
        reasons.append("Student is outside the coordinator's active department assignments")

    tenth_min = _number(criteria.get("min_tenth_percent"))
    if tenth_min is not None:
        tenth = _number(academic.tenth_percent) if academic else None
        if tenth is None or tenth < tenth_min:
            reasons.append(f"10th percentage must be at least {tenth_min:g}%")

    twelfth_min = _number(criteria.get("min_twelfth_percent"))
    diploma_min = _number(criteria.get("min_diploma_percent"))
    if twelfth_min is not None or diploma_min is not None:
        twelfth = _number(academic.twelfth_percent) if academic else None
        diploma = _number(academic.diploma_percent) if academic else None
        options = []
        if twelfth is not None:
            options.append((twelfth, twelfth_min if twelfth_min is not None else diploma_min))
        if diploma is not None:
            options.append((diploma, diploma_min if diploma_min is not None else twelfth_min))
        if not any(cutoff is not None and value >= cutoff for value, cutoff in options):
            if not options:
                reasons.append("12th/Diploma percentage is required by the eligibility criteria")
            else:
                requirements = []
                if twelfth_min is not None:
                    requirements.append(f"12th >= {twelfth_min:g}%")
                if diploma_min is not None:
                    requirements.append(f"Diploma >= {diploma_min:g}%")
                reasons.append(
                    "12th/Diploma percentage does not meet the minimum requirement "
                    f"({'; '.join(requirements)})"
                )

    cgpa_min = _number(criteria.get("min_ug_cgpa"))
    if cgpa_min is not None:
        cgpa = _number(academic.cgpa) if academic else None
        if cgpa is None or cgpa < cgpa_min:
            reasons.append(f"UG CGPA must be at least {cgpa_min:g}")

    max_active = criteria.get("max_active_backlogs")
    if max_active is not None:
        active = academic.active_backlogs if academic else None
        if active is None or active > int(max_active):
            reasons.append(f"Standing arrears must not exceed {int(max_active)}")

    max_total = criteria.get("max_total_backlogs")
    if max_total is not None:
        total = academic.total_backlogs if academic else None
        if total is None or total > int(max_total):
            reasons.append(f"Total arrears must not exceed {int(max_total)}")

    allowed_departments = criteria.get("allowed_departments") or []
    if isinstance(allowed_departments, str):
        allowed_departments = [allowed_departments]
    if allowed_departments and not any(
        _allowed_value(value, allowed_departments) for value in (department.name, department.code)
    ):
        reasons.append(f"Department must be one of: {', '.join(allowed_departments)}")

    allowed_batches = criteria.get("allowed_batches") or criteria.get("allowed_academic_batches") or []
    if isinstance(allowed_batches, str):
        allowed_batches = [allowed_batches]
    batch_values = [batch.name, str(batch.start_year), str(batch.end_year)]
    if allowed_batches and not any(_allowed_value(value, allowed_batches) for value in batch_values):
        reasons.append(f"Academic batch must be one of: {', '.join(allowed_batches)}")

    target_batch_year = criteria.get("target_batch_year")
    if target_batch_year is not None and batch.end_year != int(target_batch_year):
        reasons.append(f"Graduating batch must be {int(target_batch_year)}")

    if criteria.get("verified_only"):
        if (
            profile is None
            or academic is None
            or profile.verification_status != "approved"
            or academic.verification_status != "approved"
        ):
            reasons.append("Student profile and academic record must both be verified")

    if criteria.get("unplaced_only") and academic is None:
        reasons.append("Placement status is required by the unplaced-only criteria")
    elif criteria.get("unplaced_only") and academic and academic.is_placed:
        allowed_companies = criteria.get("allowed_placed_companies") or []
        if isinstance(allowed_companies, str):
            allowed_companies = [allowed_companies]
        placed_company = _normalized(academic.placed_company)
        if not placed_company or placed_company not in {_normalized(item) for item in allowed_companies}:
            reasons.append("Student is already placed")

    return reasons


def _candidate_text(profile: StudentProfile | None, resume: StudentResume | None) -> str:
    profile_fields = (
        profile.skills,
        profile.programming_languages,
        profile.certifications,
        profile.projects,
        profile.internships,
    ) if profile else ()
    return " ".join(value for value in (*profile_fields, resume.extracted_text if resume else "") if value)


def _score_candidate(
    corpus: str,
    jd_text: str,
    required_skills: list[str],
) -> tuple[float, list[str], list[str], dict[str, float | dict[str, int]]]:
    normalized_corpus = _normalized(corpus)
    matched_skills: list[str] = []
    missing_skills: list[str] = []
    skill_scores: dict[str, int] = {}
    for skill in required_skills:
        normalized_skill = _normalized(skill)
        if not normalized_corpus or not normalized_skill:
            score = 0
        elif len(normalized_skill) <= 2:
            score = 100 if re.search(
                rf"(?<!\w){re.escape(normalized_skill)}(?!\w)", normalized_corpus
            ) else 0
        else:
            score = fuzz.partial_ratio(normalized_skill, normalized_corpus)
        skill_scores[skill] = round(score)
        (matched_skills if score >= 85 else missing_skills).append(skill)

    skill_coverage = (
        100 * len(matched_skills) / len(required_skills) if required_skills else None
    )
    jd_relevance = (
        float(fuzz.token_set_ratio(_normalized(jd_text), normalized_corpus))
        if jd_text and normalized_corpus else (0.0 if jd_text else None)
    )
    dimensions: list[tuple[float, float]] = []
    if skill_coverage is not None:
        dimensions.append((skill_coverage, 0.7 if jd_text else 1.0))
    if jd_relevance is not None:
        dimensions.append((jd_relevance, 0.3 if required_skills else 1.0))
    total_weight = sum(weight for _, weight in dimensions)
    match_score = round(
        sum(score * weight for score, weight in dimensions) / total_weight, 2
    ) if total_weight else 0.0
    return match_score, matched_skills, missing_skills, {
        "skills_coverage": round(skill_coverage, 2) if skill_coverage is not None else 0.0,
        "jd_relevance": round(jd_relevance, 2) if jd_relevance is not None else 0.0,
        "skill_match_scores": skill_scores,
    }


def run_shortlisting(
    db: Session,
    *,
    creator: User,
    title: str,
    company_name: str,
    role_title: str,
    source_type: str,
    criteria: dict[str, Any],
    candidate_emails: list[str] | None = None,
    candidate_register_numbers: list[str] | None = None,
    candidate_pairs: list[tuple[str | None, str | None]] | None = None,
) -> ShortlistRun:
    assigned_department_ids: set[UUID] | None = None
    if creator.role == "coordinator":
        assigned_department_ids = set(db.scalars(
            select(CoordinatorDepartmentAssignment.department_id).where(
                CoordinatorDepartmentAssignment.coordinator_id == creator.id,
                CoordinatorDepartmentAssignment.is_active.is_(True),
            )
        ))

    query = (
        select(Student, User, Department, AcademicBatch, StudentProfile, StudentAcademicRecord, StudentResume)
        .join(User, User.id == Student.user_id)
        .join(Department, Department.id == Student.department_id)
        .join(AcademicBatch, AcademicBatch.id == Student.academic_batch_id)
        .outerjoin(StudentProfile, StudentProfile.student_id == Student.id)
        .outerjoin(StudentAcademicRecord, StudentAcademicRecord.student_id == Student.id)
        .outerjoin(StudentResume, StudentResume.student_id == Student.id)
        .where(Student.status == "active", User.is_active.is_(True))
        .order_by(User.full_name.asc(), Student.id.asc())
    )
    if assigned_department_ids is not None:
        if not assigned_department_ids:
            query = query.where(false())
        else:
            query = query.where(Student.department_id.in_(assigned_department_ids))
    identity_condition = _identity_filter(
        candidate_emails, candidate_register_numbers, candidate_pairs
    )
    if identity_condition is not None:
        query = query.where(identity_condition)

    rows = list(db.execute(query))
    evaluated: list[dict[str, Any]] = []
    for student, user, department, batch, profile, academic, resume in rows:
        reasons = _eligibility_reasons(
            student, department, batch, profile, academic, criteria, assigned_department_ids
        )
        evaluated.append({
            "student": student,
            "user": user,
            "profile": profile,
            "resume": resume,
            "eligible": not reasons,
            "reasons": reasons,
        })

    required_skills = criteria.get("required_skills") or []
    if isinstance(required_skills, str):
        required_skills = [item.strip() for item in re.split(r"[,;/]", required_skills) if item.strip()]
    jd_text = str(criteria.get("jd_text") or "")
    ranked = []
    for item in evaluated:
        if not item["eligible"]:
            continue
        score, matched, missing, breakdown = _score_candidate(
            _candidate_text(item["profile"], item["resume"]), jd_text, required_skills
        )
        item.update(
            match_score=score,
            matched_skills=matched,
            missing_skills=missing,
            score_breakdown=breakdown,
        )
        ranked.append(item)

    ranked.sort(key=lambda item: (
        -item["match_score"],
        _normalized(item["user"].full_name),
        str(item["student"].id),
    ))
    for rank, item in enumerate(ranked, start=1):
        item["priority_rank"] = rank

    run = ShortlistRun(
        title=title,
        company_name=company_name,
        role_title=role_title,
        created_by=creator.id,
        source_type=source_type,
        criteria=dict(criteria),
        total_evaluated=len(evaluated),
        eligible_count=len(ranked),
        shortlisted_count=len(ranked),
    )
    db.add(run)
    db.flush()
    db.add_all([
        ShortlistResult(
            run_id=run.id,
            student_id=item["student"].id,
            eligible=item["eligible"],
            ineligible_reasons=item["reasons"],
            priority_rank=item.get("priority_rank"),
            match_score=Decimal(str(item["match_score"])) if item["eligible"] else None,
            matched_skills=item.get("matched_skills", []),
            missing_skills=item.get("missing_skills", []),
            score_breakdown=item.get("score_breakdown", {}),
            decision="shortlisted" if item["eligible"] else "rejected",
            has_resume=item["resume"] is not None,
        )
        for item in evaluated
    ])
    db.commit()
    db.refresh(run)
    return run
