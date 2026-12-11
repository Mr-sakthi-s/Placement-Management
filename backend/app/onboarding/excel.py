from dataclasses import dataclass, field
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException, status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.academic import Student
from app.models.onboarding import StudentOnboardingRow
from app.models.user import User

MAX_ROWS = 5000
MAX_COLUMNS = 64
MAX_ZIP_EXPANDED_BYTES = settings.max_upload_mb * 1024 * 1024 * 40
SUPPORTED_SUFFIX = ".xlsx"


@dataclass
class ParsedOnboardingRow:
    row_number: int
    email_raw: str | None
    email_normalized: str | None
    register_number_raw: str | None
    register_number_normalized: str | None
    student_name: str | None
    validation_status: str
    validation_errors: list[dict[str, str]] = field(default_factory=list)


def _add_error(errors: list[dict[str, str]], code: str, message: str) -> None:
    if not any(error["code"] == code for error in errors):
        errors.append({"code": code, "message": message})


def _validate_archive(data: bytes) -> None:
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > 1000:
                raise HTTPException(status_code=422, detail="The workbook archive is empty or contains too many files")
            expanded = sum(entry.file_size for entry in entries)
            if expanded > MAX_ZIP_EXPANDED_BYTES:
                raise HTTPException(status_code=413, detail="The uncompressed workbook is too large")
            for entry in entries:
                if entry.file_size > 0 and entry.compress_size == 0:
                    raise HTTPException(status_code=422, detail="The workbook contains an invalid compressed file")
                if entry.compress_size and entry.file_size / entry.compress_size > 1000:
                    raise HTTPException(status_code=413, detail="The workbook compression ratio is too high")
    except BadZipFile as exc:
        raise HTTPException(status_code=422, detail="The file is not a valid .xlsx workbook") from exc


def _cell_text(cell, field_name: str, errors: list[dict[str, str]], max_length: int) -> tuple[str | None, str | None]:
    value = cell.value
    if value is None:
        return None, None
    if cell.data_type == "f" or (isinstance(value, str) and value.lstrip().startswith(("=",))):
        _add_error(errors, "formula_not_allowed", f"{field_name} must not contain a formula")
        return str(value), None
    if isinstance(value, bool):
        _add_error(errors, "invalid_value_type", f"{field_name} must be text")
        return str(value), None
    if isinstance(value, (int, float)):
        raw = str(value)
    elif isinstance(value, str):
        raw = value
    else:
        _add_error(errors, "invalid_value_type", f"{field_name} must be a text value")
        return str(value), None
    trimmed = raw.strip()
    if not trimmed:
        return raw, None
    if len(trimmed) > max_length:
        _add_error(errors, "value_too_long", f"{field_name} must be no more than {max_length} characters")
        return raw, None
    return raw, trimmed


def parse_workbook(data: bytes, filename: str, db: Session) -> list[ParsedOnboardingRow]:
    if not filename.lower().endswith(SUPPORTED_SUFFIX):
        raise HTTPException(status_code=415, detail="Only .xlsx Excel workbooks are supported")
    if not data:
        raise HTTPException(status_code=422, detail="The uploaded workbook is empty")
    max_upload_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_upload_bytes:
        raise HTTPException(status_code=413, detail=f"Workbook exceeds the {settings.max_upload_mb} MB upload limit")
    if not data.startswith(b"PK"):
        raise HTTPException(status_code=422, detail="The file is not a valid .xlsx workbook")
    _validate_archive(data)
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except (InvalidFileException, ValueError, OSError, BadZipFile) as exc:
        raise HTTPException(status_code=422, detail="The uploaded file could not be read as an .xlsx workbook") from exc
    try:
        worksheet = next((sheet for sheet in workbook.worksheets if sheet.sheet_state == "visible"), None)
        if worksheet is None:
            raise HTTPException(status_code=422, detail="The workbook has no visible worksheet")
        if worksheet.max_column and worksheet.max_column > MAX_COLUMNS:
            raise HTTPException(status_code=422, detail=f"The worksheet exceeds the {MAX_COLUMNS}-column limit")
        first_row = next(worksheet.iter_rows(min_row=1, max_row=1), ())
        header_map: dict[str, int] = {}
        duplicate_headers: set[str] = set()
        for index, cell in enumerate(first_row):
            if cell.data_type == "f":
                raise HTTPException(status_code=422, detail="Header cells cannot contain formulas")
            header = " ".join(str(cell.value or "").strip().casefold().split())
            if not header:
                continue
            if header in header_map:
                duplicate_headers.add(header)
            else:
                header_map[header] = index
        if duplicate_headers:
            raise HTTPException(status_code=422, detail="The worksheet contains duplicate column headers")
        if "student email" not in header_map:
            raise HTTPException(status_code=422, detail="Required column 'Student Email' is missing")
        email_index = header_map["student email"]
        register_index = header_map.get("register number")
        name_index = header_map.get("student name")
        raw_rows: list[tuple[int, tuple]] = []
        for row_number, cells in enumerate(worksheet.iter_rows(min_row=2), start=2):
            if row_number > MAX_ROWS + 1:
                raise HTTPException(status_code=413, detail=f"The workbook exceeds the {MAX_ROWS}-row limit")
            raw_rows.append((row_number, cells))
        while raw_rows and not any(cell.value is not None for cell in raw_rows[-1][1]):
            raw_rows.pop()
        if not raw_rows:
            raise HTTPException(status_code=422, detail="The workbook contains no student data rows")

        parsed: list[ParsedOnboardingRow] = []
        seen_emails: set[str] = set()
        seen_registers: set[str] = set()
        for row_number, cells in raw_rows:
            errors: list[dict[str, str]] = []
            if any(cell.data_type == "f" for cell in cells):
                _add_error(errors, "formula_not_allowed", "Formula cells are not allowed")
            if not any(cell.value is not None and str(cell.value).strip() for cell in cells):
                _add_error(errors, "empty_row", "This row is empty")

            email_cell = cells[email_index] if email_index < len(cells) else None
            email_raw, email_text = _cell_text(email_cell, "Student Email", errors, 254) if email_cell else (None, None)
            email_normalized = None
            if not email_text:
                if not any(error["code"] == "empty_row" for error in errors):
                    _add_error(errors, "missing_email", "Student Email is required")
            else:
                try:
                    validated = validate_email(email_text, check_deliverability=False)
                    email_normalized = validated.normalized.casefold()
                except EmailNotValidError:
                    _add_error(errors, "invalid_email", "Student Email is not a valid email address")

            register_raw = register_text = None
            register_normalized = None
            if register_index is not None:
                register_cell = cells[register_index] if register_index < len(cells) else None
                register_raw, register_text = _cell_text(register_cell, "Register Number", errors, 80) if register_cell else (None, None)
                if register_text:
                    register_normalized = register_text.casefold()

            name_raw = name_text = None
            if name_index is not None:
                name_cell = cells[name_index] if name_index < len(cells) else None
                name_raw, name_text = _cell_text(name_cell, "Student Name", errors, 160) if name_cell else (None, None)

            if email_normalized:
                if email_normalized in seen_emails:
                    _add_error(errors, "duplicate_email_in_file", "Student Email is duplicated in this workbook")
                seen_emails.add(email_normalized)
            if register_normalized:
                if register_normalized in seen_registers:
                    _add_error(errors, "duplicate_register_number_in_file", "Register Number is duplicated in this workbook")
                seen_registers.add(register_normalized)

            duplicate_codes = {"duplicate_email_in_file", "duplicate_register_number_in_file"}
            validation_status = "duplicate" if any(error["code"] in duplicate_codes for error in errors) else "invalid" if errors else "valid"
            parsed.append(ParsedOnboardingRow(
                row_number=row_number,
                email_raw=email_raw,
                email_normalized=email_normalized,
                register_number_raw=register_raw,
                register_number_normalized=register_normalized,
                student_name=name_text,
                validation_status=validation_status,
                validation_errors=errors,
            ))

        emails = {row.email_normalized for row in parsed if row.email_normalized}
        registers = {row.register_number_normalized for row in parsed if row.register_number_normalized}
        existing_emails = set()
        existing_registers = set()
        if emails:
            existing_emails = set(db.scalars(select(func.lower(func.trim(User.email))).where(
                func.lower(func.trim(User.email)).in_(emails)
            )))
        if registers:
            existing_registers = set(db.scalars(select(func.lower(func.trim(Student.register_number))).where(
                Student.register_number.is_not(None),
                func.lower(func.trim(Student.register_number)).in_(registers),
            )))
        for row in parsed:
            if row.email_normalized in existing_emails:
                _add_error(row.validation_errors, "already_registered_email", "This email is already registered")
            if row.register_number_normalized in existing_registers:
                _add_error(row.validation_errors, "register_number_exists", "This register number is already registered")
            if any(error["code"] in {"already_registered_email", "register_number_exists"} for error in row.validation_errors):
                row.validation_status = "duplicate"
            elif row.validation_errors and row.validation_status != "duplicate":
                row.validation_status = "invalid"
        return parsed
    finally:
        workbook.close()


def template_workbook() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Students"
    sheet.append(["Student Email", "Register Number", "Student Name"])
    sheet.append(["SAMPLE - REMOVE BEFORE UPLOAD", "SAMPLE-0000", "SAMPLE ROW - REMOVE BEFORE UPLOAD"])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:C2"
    sheet.column_dimensions["A"].width = 42
    sheet.column_dimensions["B"].width = 24
    sheet.column_dimensions["C"].width = 42
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="173D5B")
        cell.alignment = Alignment(vertical="center")
    for cell in sheet[2]:
        cell.font = Font(italic=True, color="9A4035")
        cell.fill = PatternFill("solid", fgColor="FFF2F0")

    instructions = workbook.create_sheet("Instructions")
    instructions.append(["Student onboarding template instructions"])
    instructions.append(["Keep the column headers exactly as provided."])
    instructions.append(["Student Email is required. Register Number and Student Name are optional."])
    instructions.append(["Remove the clearly marked sample row before uploading."])
    instructions.append(["Upload an .xlsx workbook. Do not enter academic marks or personal information."])
    instructions.column_dimensions["A"].width = 105
    instructions["A1"].font = Font(bold=True, size=14, color="173D5B")
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()
