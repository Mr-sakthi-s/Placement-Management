from io import BytesIO
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.academic import AcademicBatch, Department, Student
from app.models.profile import StudentAcademicRecord, StudentProfile
from app.models.shortlisting import ShortlistResult, ShortlistRun
from app.models.user import User

STANDARD_COLUMNS = [
    "S.No",
    "University Registration Number",
    "Name",
    "Department",
    "Batch",
    "10th %",
    "12th %",
    "Diploma %",
    "UG CGPA",
    "Standing Arrears",
    "Total Arrears",
    "Phone",
    "Email",
    "Placement Status",
]
SHORTLIST_COLUMNS = [
    "Eligibility Status",
    "Priority Rank",
    "Match Score %",
    "Matched Skills",
    "Missing Skills",
    "Decision",
    "Ineligible Reasons",
]
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def export_shortlist_workbook(db: Session, run_id: UUID) -> bytes:
    run = db.get(ShortlistRun, run_id)
    if run is None:
        raise ValueError("Shortlist run not found")
    query = (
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
        .order_by(
            ShortlistResult.eligible.desc(),
            ShortlistResult.priority_rank.asc().nulls_last(),
            User.full_name.asc(),
        )
    )
    rows = list(db.execute(query))

    workbook = Workbook()
    worksheet = workbook.active
    if worksheet is None:
        raise RuntimeError("The Excel workbook has no active worksheet")
    worksheet.title = "Shortlist"
    headers = STANDARD_COLUMNS + SHORTLIST_COLUMNS
    worksheet.append(headers)
    for serial, (
        result, student, user, department, batch, profile, academic,
    ) in enumerate(rows, start=1):
        worksheet.append([
            serial,
            student.register_number,
            user.full_name,
            department.name,
            batch.name,
            float(academic.tenth_percent) if academic and academic.tenth_percent is not None else None,
            float(academic.twelfth_percent) if academic and academic.twelfth_percent is not None else None,
            float(academic.diploma_percent) if academic and academic.diploma_percent is not None else None,
            float(academic.cgpa) if academic and academic.cgpa is not None else None,
            academic.active_backlogs if academic else None,
            academic.total_backlogs if academic else None,
            profile.phone if profile else None,
            user.email,
            (
                f"Placed - {academic.placed_company}"
                if academic and academic.is_placed and academic.placed_company
                else "Placed" if academic and academic.is_placed else "Unplaced"
            ),
            "Eligible" if result.eligible else "Ineligible",
            result.priority_rank,
            float(result.match_score) if result.match_score is not None else None,
            ", ".join(result.matched_skills or []),
            ", ".join(result.missing_skills or []),
            result.decision,
            "; ".join(result.ineligible_reasons or []),
        ])

    for row in worksheet.iter_rows(min_row=1):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"

    header_fill = PatternFill("solid", fgColor="1F4E78")
    for cell in worksheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    for index, header in enumerate(headers, start=1):
        values = [len(str(header))]
        values.extend(
            len(str(worksheet.cell(row=row, column=index).value or ""))
            for row in range(2, worksheet.max_row + 1)
        )
        worksheet.column_dimensions[get_column_letter(index)].width = min(max(max(values) + 2, 12), 42)

    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()
