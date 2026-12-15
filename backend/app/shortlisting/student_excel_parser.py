import math
import re
from dataclasses import asdict, dataclass
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from email_validator import EmailNotValidError, validate_email
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

MAX_ROWS = 10000
MAX_COLUMNS = 128


@dataclass
class StudentDatabaseRow:
    row_number: int
    sheet_name: str
    student_name: str | None = None
    email_raw: str | None = None
    email_normalized: str | None = None
    register_number_raw: str | None = None
    register_number_normalized: str | None = None
    department: str | None = None
    academic_batch: str | None = None
    target_batch_year: int | None = None
    ug_cgpa: float | None = None
    tenth_percent: float | None = None
    twelfth_percent: float | None = None
    diploma_percent: float | None = None
    active_backlogs: int = 0
    total_backlogs: int = 0
    placed_company: str | None = None
    is_placed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _validate_archive(data: bytes, max_upload_mb: int) -> None:
    if not data:
        raise ValueError("The uploaded workbook is empty")
    if not data.startswith(b"PK"):
        raise ValueError("The file is not a valid .xlsx workbook")
    max_expanded = max_upload_mb * 1024 * 1024 * 40
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > 1000:
                raise ValueError("The workbook archive is empty or contains too many files")
            expanded = sum(entry.file_size for entry in entries)
            if expanded > max_expanded:
                raise ValueError("The uncompressed workbook is too large")
            for entry in entries:
                if entry.file_size > 0 and entry.compress_size == 0:
                    raise ValueError("The workbook contains an invalid compressed file")
                if entry.compress_size and entry.file_size / entry.compress_size > 1000:
                    raise ValueError("The workbook compression ratio is too high")
    except BadZipFile as error:
        raise ValueError("The file is not a valid .xlsx workbook") from error


def _normalize_header(value) -> str:
    if value is None:
        return ""
    text = str(value).strip().casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _header_aliases(header: str) -> set[str]:
    aliases: set[str] = set()
    compact = header.replace(" ", "")
    if header in {"email", "email id", "email address", "student email", "mail id", "college email"}:
        aliases.add("email")
    if header in {
        "register number", "registration number", "roll number", "student register number",
        "university register number", "university registration number", "register no", "roll no",
    }:
        aliases.add("register_number")
    if header in {"student name", "name", "full name", "candidate name"}:
        aliases.add("student_name")
    if header in {"department", "branch", "dept", "department name", "course department"}:
        aliases.add("department")
    if header in {"academic batch", "batch", "batch year", "target batch", "graduation year", "passing year"}:
        aliases.add("academic_batch")
    if "cgpa" in compact or ("ug" in header and "cgpa" in header):
        aliases.add("ug_cgpa")
    if header in {"10th", "10 th", "10th percent", "10th percentage", "ssc percent", "x percent", "x percentage"}:
        aliases.add("tenth_percent")
    if header in {"12th", "12 th", "12th percent", "12th percentage", "hsc percent", "xii percent", "xii percentage"}:
        aliases.add("twelfth_percent")
    if "diploma" in header and ("percent" in header or "percentage" in header or header == "diploma"):
        aliases.add("diploma_percent")
    if header in {"active backlogs", "active arrears", "current backlogs", "current arrears", "active backlog"}:
        aliases.add("active_backlogs")
    if header in {"total backlogs", "total arrears", "history of arrears", "backlogs total", "total backlog"}:
        aliases.add("total_backlogs")
    if header in {"placed", "is placed", "placement status"}:
        aliases.add("is_placed")
    if header in {"placed company", "company placed", "company name", "employer", "selected company"}:
        aliases.add("placed_company")
    return aliases


def _detect_header(worksheet) -> tuple[int, dict[str, int]]:
    best_row = 0
    best_map: dict[str, int] = {}
    for row_number in range(1, min(25, worksheet.max_row or 0) + 1):
        header_map: dict[str, int] = {}
        for index, cell in enumerate(worksheet[row_number], start=1):
            if cell.data_type == "f":
                continue
            header = _normalize_header(cell.value)
            for alias in _header_aliases(header):
                header_map.setdefault(alias, index)
        score = sum(alias in header_map for alias in ("email", "register_number", "ug_cgpa", "tenth_percent", "twelfth_percent", "active_backlogs"))
        if score > sum(alias in best_map for alias in ("email", "register_number", "ug_cgpa", "tenth_percent", "twelfth_percent", "active_backlogs")):
            best_row = row_number
            best_map = header_map
    if best_row == 0 or not ("email" in best_map or "register_number" in best_map):
        raise ValueError("Could not detect a student database header row")
    return best_row, best_map


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    if text.casefold() in {"", "-", "nan", "none", "null"}:
        return None
    return text


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    text = _text(value)
    if text is None:
        return None
    try:
        number = float(text.replace("%", "").replace(",", "").strip())
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) else None


def _integer(value, default: int = 0) -> int:
    number = _number(value)
    if number is None:
        return default
    return max(0, int(number))


def _boolean(value) -> bool:
    text = (_text(value) or "").casefold()
    return text in {"yes", "y", "true", "1", "placed", "selected"}


def _normalized_email(value) -> tuple[str | None, str | None]:
    raw = _text(value)
    if raw is None:
        return None, None
    try:
        return raw, validate_email(raw, check_deliverability=False).normalized.casefold()
    except EmailNotValidError:
        return raw, None


def parse_student_database(data: bytes, filename: str = "student_database.xlsx", max_upload_mb: int = 10) -> list[StudentDatabaseRow]:
    if not filename.casefold().endswith(".xlsx"):
        raise ValueError("Only .xlsx student database workbooks are supported")
    if len(data) > max_upload_mb * 1024 * 1024:
        raise ValueError(f"Workbook exceeds the {max_upload_mb} MB upload limit")
    _validate_archive(data, max_upload_mb)

    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except (InvalidFileException, ValueError, OSError, BadZipFile) as error:
        raise ValueError("The uploaded file could not be read as an .xlsx workbook") from error

    try:
        parsed: list[StudentDatabaseRow] = []
        visible_sheets = [sheet for sheet in workbook.worksheets if sheet.sheet_state == "visible"]
        if not visible_sheets:
            raise ValueError("The workbook has no visible worksheet")

        for worksheet in visible_sheets:
            if worksheet.max_column and worksheet.max_column > MAX_COLUMNS:
                raise ValueError(f"The worksheet exceeds the {MAX_COLUMNS}-column limit")
            try:
                header_row, header_map = _detect_header(worksheet)
            except ValueError:
                continue

            for row_number in range(header_row + 1, min((worksheet.max_row or header_row) + 1, MAX_ROWS + header_row + 1)):
                values = [cell.value for cell in worksheet[row_number]]
                if not any(_text(value) is not None for value in values):
                    continue

                def get(alias: str):
                    index = header_map.get(alias)
                    if index is None:
                        return None
                    return values[index - 1] if index - 1 < len(values) else None

                email_raw, email_normalized = _normalized_email(get("email"))
                register_raw = _text(get("register_number"))
                batch_text = _text(get("academic_batch"))
                batch_year = None
                if batch_text:
                    match = re.search(r"20\d{2}", batch_text)
                    if match:
                        batch_year = int(match.group(0))

                placed_company = _text(get("placed_company"))
                is_placed = _boolean(get("is_placed")) or placed_company is not None
                parsed.append(StudentDatabaseRow(
                    row_number=row_number,
                    sheet_name=worksheet.title,
                    student_name=_text(get("student_name")),
                    email_raw=email_raw,
                    email_normalized=email_normalized,
                    register_number_raw=register_raw,
                    register_number_normalized=register_raw.casefold() if register_raw else None,
                    department=_text(get("department")),
                    academic_batch=batch_text,
                    target_batch_year=batch_year,
                    ug_cgpa=_number(get("ug_cgpa")),
                    tenth_percent=_number(get("tenth_percent")),
                    twelfth_percent=_number(get("twelfth_percent")),
                    diploma_percent=_number(get("diploma_percent")),
                    active_backlogs=_integer(get("active_backlogs"), 0),
                    total_backlogs=_integer(get("total_backlogs"), 0),
                    placed_company=placed_company,
                    is_placed=is_placed,
                ))

        if not parsed:
            raise ValueError("The workbook contains no student data rows")
        return parsed
    finally:
        workbook.close()
