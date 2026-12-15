import asyncio
from email.message import EmailMessage
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pymupdf
from fastapi import UploadFile
from openpyxl import Workbook
from openpyxl import load_workbook
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.academic import AcademicBatch, CoordinatorDepartmentAssignment, Department, Student
from app.models.profile import StudentAcademicRecord, StudentProfile
from app.models.shortlisting import ShortlistResult, StudentResume
from app.models.user import User
from app.profiles.router import upload_my_resume
from app.schemas.shortlisting import ShortlistDecisionUpdateRequest
from app.shortlisting import coordinator_router
from app.shortlisting.api import _run_response
from app.shortlisting.document_parser import parse_document
from app.shortlisting.excel_exporter import (
    SHORTLIST_COLUMNS, STANDARD_COLUMNS, export_shortlist_workbook,
)
from app.shortlisting.ranking_engine import run_shortlisting
from app.shortlisting.student_excel_parser import parse_student_database


@compiles(PGUUID, "sqlite")
def compile_uuid_for_sqlite(type_, compiler, **kwargs):
    return "CHAR(36)"


def _foreign_keys(connection, record):
    connection.execute("PRAGMA foreign_keys=ON")


class ShortlistingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(f"sqlite:///{Path(self.temp_dir.name) / 'shortlisting.db'}")
        event.listen(self.engine, "connect", _foreign_keys)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = self._user("admin@example.invalid", "administrator")
        self.coordinator = self._user("coord@example.invalid", "coordinator")
        self.cse = Department(name="Computing", code="CSE", is_active=True)
        self.eee = Department(name="Electrical", code="EEE", is_active=True)
        self.batch = AcademicBatch(name="2024-2028", start_year=2024, end_year=2028, status="active")
        self.db.add_all([self.cse, self.eee, self.batch])
        self.db.commit()
        self.db.add(CoordinatorDepartmentAssignment(
            coordinator_id=self.coordinator.id, department_id=self.cse.id, is_active=True,
        ))
        self.db.commit()
        self.eligible = self._student(
            "eligible@example.invalid", "CSE-01", self.cse, skills="Python, SQL",
            resume_text="Built production Python and SQL applications",
        )
        self.low_score = self._student(
            "low@example.invalid", "CSE-02", self.cse, tenth=60, skills="Java",
        )
        self.out_of_scope = self._student(
            "other@example.invalid", "EEE-01", self.eee, skills="Python",
        )

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def _user(self, email, role):
        user = User(
            id=uuid4(), email=email, full_name=email.split("@")[0].title(),
            password_hash="hash", role=role, is_active=True, must_change_password=False,
        )
        self.db.add(user)
        self.db.commit()
        return user

    def _student(
        self, email, register_number, department, *, tenth=85, twelfth=82, cgpa=8.2,
        active_backlogs=0, total_backlogs=0, is_placed=False, placed_company=None,
        skills="", resume_text=None,
    ):
        user = self._user(email, "student")
        student = Student(
            id=uuid4(), user_id=user.id, department_id=department.id,
            academic_batch_id=self.batch.id, register_number=register_number, status="active",
        )
        self.db.add(student)
        self.db.flush()
        self.db.add_all([
            StudentProfile(
                student_id=student.id, skills=skills, verification_status="approved",
            ),
            StudentAcademicRecord(
                student_id=student.id, tenth_percent=tenth, twelfth_percent=twelfth,
                diploma_percent=None, cgpa=cgpa, active_backlogs=active_backlogs,
                total_backlogs=total_backlogs, is_placed=is_placed, placed_company=placed_company,
                verification_status="approved",
            ),
        ])
        if resume_text:
            self.db.add(StudentResume(
                student_id=student.id, original_filename="resume.pdf",
                stored_path="resumes/resume.pdf", file_size_bytes=100,
                extracted_text=resume_text,
            ))
        self.db.commit()
        return student

    def test_coordinator_scope_hard_filters_and_resume_priority(self):
        slightly_matched = self._student(
            "slightly@example.invalid", "CSE-03", self.cse, skills="Python",
            resume_text="Python scripting",
        )
        run = run_shortlisting(
            self.db,
            creator=self.coordinator,
            title="Python Engineer",
            company_name="Example",
            role_title="Engineer",
            source_type="manual",
            criteria={
                "min_tenth_percent": 70,
                "min_twelfth_percent": 75,
                "min_ug_cgpa": 7,
                "max_active_backlogs": 0,
                "max_total_backlogs": 1,
                "allowed_departments": ["CSE"],
                "target_batch_year": 2028,
                "verified_only": True,
                "required_skills": ["Python", "SQL"],
                "jd_text": "Build Python and SQL services",
            },
        )
        results = {item.student_id: item for item in self.db.query(ShortlistResult).filter_by(run_id=run.id)}
        self.assertEqual(run.total_evaluated, 3)
        self.assertEqual(run.eligible_count, 2)
        self.assertNotIn(self.out_of_scope.id, results)
        self.assertTrue(results[self.eligible.id].eligible)
        self.assertEqual(results[self.eligible.id].priority_rank, 1)
        self.assertEqual(results[slightly_matched.id].priority_rank, 2)
        self.assertEqual(results[self.eligible.id].matched_skills, ["Python", "SQL"])
        self.assertGreater(float(results[self.eligible.id].match_score), 80)
        self.assertEqual(results[self.low_score.id].ineligible_reasons, ["10th percentage must be at least 70%"])
        self.assertEqual(_run_response(self.db, run).results[0].student_id, self.eligible.id)

    def test_coordinator_can_update_decision_and_shortlisted_count(self):
        run = run_shortlisting(
            self.db,
            creator=self.coordinator,
            title="Decision review",
            company_name="Example",
            role_title="Engineer",
            source_type="manual",
            criteria={},
        )
        endpoint = next(
            route.endpoint
            for route in coordinator_router.router.routes
            if getattr(route, "path", "").endswith("/results/{student_id}")
        )
        updated = endpoint(
            run.id,
            self.eligible.id,
            ShortlistDecisionUpdateRequest(decision="waitlisted"),
            self.coordinator,
            self.db,
        )
        self.assertEqual(updated.decision, "waitlisted")
        self.assertEqual(self.db.get(type(run), run.id).shortlisted_count, 1)

    def test_diploma_alternative_and_allowed_placed_company_exception(self):
        eligible_record = self.db.query(StudentAcademicRecord).filter_by(
            student_id=self.eligible.id
        ).one()
        eligible_record.twelfth_percent = None
        eligible_record.diploma_percent = 82
        eligible_record.is_placed = True
        eligible_record.placed_company = "Acme"
        rejected_record = self.db.query(StudentAcademicRecord).filter_by(
            student_id=self.low_score.id
        ).one()
        rejected_record.is_placed = True
        rejected_record.placed_company = "Other Co"
        self.db.commit()

        run = run_shortlisting(
            self.db,
            creator=self.admin,
            title="Diploma and placement filters",
            company_name="Example",
            role_title="Engineer",
            source_type="manual",
            criteria={
                "min_twelfth_percent": 75,
                "allowed_batches": ["2024-2028"],
                "unplaced_only": True,
                "allowed_placed_companies": ["Acme"],
            },
        )
        results = {
            item.student_id: item
            for item in self.db.query(ShortlistResult).filter_by(run_id=run.id)
        }
        self.assertTrue(results[self.eligible.id].eligible)
        self.assertEqual(results[self.low_score.id].ineligible_reasons, ["Student is already placed"])

    def test_uploaded_candidate_identifiers_and_excel_export_columns(self):
        run = run_shortlisting(
            self.db,
            creator=self.admin,
            title="Candidate upload",
            company_name="Example",
            role_title="Engineer",
            source_type="excel",
            criteria={"required_skills": ["Python"]},
            candidate_pairs=[("eligible@example.invalid", "STALE-REGISTER")],
        )
        results = list(self.db.query(ShortlistResult).filter_by(run_id=run.id))
        self.assertEqual([item.student_id for item in results], [self.eligible.id])

        data = export_shortlist_workbook(self.db, run.id)
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
        worksheet = workbook["Shortlist"]
        headers = [cell.value for cell in next(worksheet.iter_rows(min_row=1, max_row=1))]
        self.assertEqual(headers, STANDARD_COLUMNS + SHORTLIST_COLUMNS)
        values = [cell.value for cell in next(worksheet.iter_rows(min_row=2, max_row=2))]
        self.assertEqual(values[1], "CSE-01")
        self.assertEqual(values[14], "Eligible")
        self.assertEqual(values[19], "shortlisted")
        workbook.close()

        self.db.get(User, self.db.query(Student).filter_by(id=self.eligible.id).one().user_id).full_name = "=1+1"
        self.db.commit()
        safe_workbook = load_workbook(BytesIO(export_shortlist_workbook(self.db, run.id)), data_only=False)
        name_cell = safe_workbook["Shortlist"]["C2"]
        self.assertEqual(name_cell.value, "=1+1")
        self.assertEqual(name_cell.data_type, "s")
        safe_workbook.close()

    def test_jd_parsing_accepts_eml_pdf_and_xlsx(self):
        eml = EmailMessage()
        eml["Subject"] = "Backend engineer opening"
        eml.set_content(
            "Company: Acme\nRole: Backend Engineer\n"
            "10th: 70%\n12th: 75%\nUG CGPA: 7.5\n"
            "Required skills: Python, SQL\n"
            "Active arrears: 0 maximum\nTotal arrears: 1 maximum\n"
            "Allowed departments: CSE, ECE\n"
        )
        parsed_eml = parse_document(eml.as_bytes(), "role.eml")
        self.assertEqual(parsed_eml.company_name, "Acme")
        self.assertEqual(parsed_eml.required_skills, ["Python", "SQL"])
        self.assertEqual(parsed_eml.min_tenth_percent, 70)
        self.assertEqual(parsed_eml.min_twelfth_percent, 75)
        self.assertEqual(parsed_eml.min_ug_cgpa, 7.5)
        self.assertEqual(parsed_eml.max_total_backlogs, 1)

        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 72), "Company: Acme\nRole: Analyst\nRequired skills: Java, SQL")
        pdf_content = document.tobytes()
        document.close()
        parsed_pdf = parse_document(pdf_content, "role.pdf")
        self.assertEqual(parsed_pdf.role_title, "Analyst")
        self.assertEqual(parsed_pdf.required_skills, ["Java", "SQL"])

        workbook = Workbook()
        worksheet = workbook.active
        for line in (
            "Company: Acme", "Role: Data Engineer", "10th: 65%", "12th: 70%",
            "Required skills: Python, Spark",
        ):
            worksheet.append([line])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        parsed_xlsx = parse_document(output.getvalue(), "role.xlsx")
        self.assertEqual(parsed_xlsx.role_title, "Data Engineer")
        self.assertEqual(parsed_xlsx.min_tenth_percent, 65)
        self.assertEqual(parsed_xlsx.required_skills, ["Python", "Spark"])

    def test_candidate_workbook_detects_headers_on_second_row(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Placement Department Candidates"])
        worksheet.append(["University Registration Number", "Email", "Name"])
        worksheet.append(["ROW-02", "row2@example.com", "Row Two"])
        output = BytesIO()
        workbook.save(output)
        workbook.close()

        parsed = parse_student_database(output.getvalue(), "candidates.xlsx")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].row_number, 3)
        self.assertEqual(parsed[0].email_normalized, "row2@example.com")
        self.assertEqual(parsed[0].register_number_normalized, "row-02")

    def test_eligibility_rejects_academic_cutoffs_and_backlog_history(self):
        tenth_fail = self._student("tenth@example.invalid", "CSE-10", self.cse, tenth=59)
        twelfth_fail = self._student("twelfth@example.invalid", "CSE-11", self.cse, twelfth=64)
        cgpa_fail = self._student("cgpa@example.invalid", "CSE-12", self.cse, cgpa=6.4)
        current_arrears = self._student(
            "current@example.invalid", "CSE-13", self.cse, active_backlogs=2, total_backlogs=2,
        )
        historical_arrears = self._student(
            "history@example.invalid", "CSE-14", self.cse, total_backlogs=3,
        )
        run = run_shortlisting(
            self.db,
            creator=self.admin,
            title="Academic hard filters",
            company_name="Example",
            role_title="Engineer",
            source_type="manual",
            criteria={
                "min_tenth_percent": 60,
                "min_twelfth_percent": 65,
                "min_ug_cgpa": 6.5,
                "max_active_backlogs": 1,
                "max_total_backlogs": 2,
            },
        )
        results = {
            item.student_id: item
            for item in self.db.query(ShortlistResult).filter_by(run_id=run.id)
        }
        expected_reasons = {
            tenth_fail.id: "10th percentage must be at least 60%",
            twelfth_fail.id: "12th/Diploma percentage does not meet the minimum requirement (12th >= 65%)",
            cgpa_fail.id: "UG CGPA must be at least 6.5",
            current_arrears.id: "Standing arrears must not exceed 1",
            historical_arrears.id: "Total arrears must not exceed 2",
        }
        for student_id, reason in expected_reasons.items():
            self.assertFalse(results[student_id].eligible)
            self.assertIn(reason, results[student_id].ineligible_reasons)

    def test_resume_pdf_upload_extracts_text_and_persists_resume(self):
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 72), "Python developer with SQL and cloud platform experience")
        pdf_content = document.tobytes()
        document.close()
        student_user = self.db.get(User, self.eligible.user_id)

        with tempfile.TemporaryDirectory() as upload_dir:
            with patch("app.profiles.router.settings.upload_dir", upload_dir):
                result = asyncio.run(upload_my_resume(
                    UploadFile(file=BytesIO(pdf_content), filename="resume.pdf"),
                    student_user,
                    self.db,
                ))
            self.assertIn("Python developer", result.extracted_text)
            self.assertEqual(result.student_id, self.eligible.id)
            self.assertTrue(Path(result.stored_path).is_file())


if __name__ == "__main__":
    unittest.main()
