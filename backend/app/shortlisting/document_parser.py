import re
from dataclasses import asdict, dataclass, field
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import pymupdf as fitz
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


@dataclass
class ExtractedCriteria:
    company_name: str | None = None
    role_title: str | None = None
    jd_text: str = ""
    required_skills: list[str] = field(default_factory=list)
    min_tenth_percent: float | None = None
    min_twelfth_percent: float | None = None
    min_diploma_percent: float | None = None
    min_ug_cgpa: float | None = None
    max_active_backlogs: int | None = None
    max_total_backlogs: int | None = None
    allowed_departments: list[str] = field(default_factory=list)
    allowed_batches: list[str] = field(default_factory=list)
    target_batch_year: int | None = None
    unplaced_only: bool = False
    allowed_placed_companies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str):
        if data.strip():
            self.parts.append(data.strip())

    def text(self) -> str:
        return "\n".join(self.parts)


def _html_to_text(value: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(value)
    return parser.text()


def parse_pasted_text(text: str) -> ExtractedCriteria:
    return extract_criteria(text or "")


def parse_eml(data: bytes) -> ExtractedCriteria:
    message = BytesParser(policy=policy.default).parsebytes(data)
    parts: list[str] = []

    if message.is_multipart():
        for part in message.walk():
            if part.get_content_maintype() == "multipart" or part.get("Content-Disposition"):
                continue
            if part.get_content_type() in {"text/plain", "text/html"}:
                payload = part.get_payload(decode=True) or b""
                text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
                if part.get_content_type() == "text/html":
                    text = _html_to_text(text)
                parts.append(text)
    else:
        payload = message.get_payload(decode=True) or b""
        text = payload.decode(message.get_content_charset() or "utf-8", errors="replace")
        parts.append(_html_to_text(text) if message.get_content_type() == "text/html" else text)

    text = "\n".join(parts).strip()
    if subject := str(message.get("subject") or "").strip():
        text = f"Subject: {subject}\n{text}"
    return extract_criteria(text)


def parse_pdf(data: bytes) -> ExtractedCriteria:
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as error:
        raise ValueError("The PDF could not be opened") from error
    try:
        text = "\n".join(page.get_text("text") for page in document)
    finally:
        document.close()
    return extract_criteria(text)


def _validate_xlsx_archive(data: bytes, max_upload_mb: int) -> None:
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


def parse_xlsx(data: bytes, max_upload_mb: int = 10) -> ExtractedCriteria:
    if len(data) > max_upload_mb * 1024 * 1024:
        raise ValueError(f"Workbook exceeds the {max_upload_mb} MB upload limit")
    _validate_xlsx_archive(data, max_upload_mb)
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
    except (InvalidFileException, ValueError, OSError, BadZipFile) as error:
        raise ValueError("The uploaded file could not be read as an .xlsx workbook") from error

    try:
        text_parts: list[str] = []
        for worksheet in workbook.worksheets:
            if worksheet.sheet_state != "visible":
                continue
            if worksheet.max_column and worksheet.max_column > 64:
                raise ValueError("The worksheet exceeds the 64-column limit")
            for row in worksheet.iter_rows():
                if values := [str(cell.value).strip() for cell in row if cell.value is not None]:
                    text_parts.append(" | ".join(values))
        return extract_criteria("\n".join(text_parts))
    finally:
        workbook.close()


def parse_document(data: bytes, filename: str, pasted_text: str | None = None, max_upload_mb: int = 10) -> ExtractedCriteria:
    suffix = filename.rsplit(".", 1)[-1].casefold() if filename else ""
    if pasted_text and pasted_text.strip():
        return parse_pasted_text(pasted_text)
    if len(data) > max_upload_mb * 1024 * 1024:
        raise ValueError(f"Document exceeds the {max_upload_mb} MB upload limit")
    if suffix == "eml":
        return parse_eml(data)
    if suffix == "pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("The PDF has invalid magic bytes")
        return parse_pdf(data)
    if suffix == "xlsx":
        return parse_xlsx(data, max_upload_mb)
    raise ValueError("Supported document types are .eml, .pdf, and .xlsx")


def _first_match(text: str, patterns: list[str]) -> str | None:
    for pattern in patterns:
        if match := re.search(pattern, text, flags=re.I):
            value = match.group(1).strip(" :-\r\n")
            return value or None
    return None


def _percent_cutoffs(text: str) -> dict[str, float | None]:
    values: dict[str, float | None] = {
        "tenth": None,
        "twelfth": None,
        "diploma": None,
        "cgpa": None,
    }
    label_patterns = {
        "tenth": r"(?:10th|10/10|tenth|ssc|x\b)",
        "twelfth": r"(?:12th|12/12|twelfth|hsc|xii\b)",
        "diploma": r"diploma",
    }
    for key, label in label_patterns.items():
        pattern = rf"(?:{label})[^\n;,.]*?([><]?\s*=?\s*\d{{1,2}}(?:\.\d+)?)\s*(?:%|percent)"
        if match := re.search(pattern, text, flags=re.I):
            values[key] = float(re.sub(r"[^0-9.]", "", match.group(1)))

    if cgpa_match := re.search(r"(?:UG|graduation|CGPA|B\.Tech|B\.E\.)[^\n;,.]*?([><]?\s*=?\s*\d(?:\.\d+)?)\s*(?:CGPA|out of 10)?", text, flags=re.I):
        values["cgpa"] = float(re.sub(r"[^0-9.]", "", cgpa_match.group(1)))

    if values["cgpa"] is None:
        if percentage_match := re.search(r"(?:UG|graduation|CGPA)[^\n;,.]*?(?:above|at least|minimum|min\.?)\s*(\d{2}(?:\.\d+)?)\s*(?:%|percent)", text, flags=re.I):
            percent = float(percentage_match.group(1))
            values["cgpa"] = round(percent / 10, 2)
    return values


def extract_criteria(text: str) -> ExtractedCriteria:
    normalized = re.sub(r"[\t ]+", " ", re.sub(r"\r\n?", "\n", text)).strip()

    company = _first_match(normalized, [
        r"(?:company|organization|employer)\s*(?:name)?\s*[:|-]\s*(.+)",
    ])
    role = _first_match(normalized, [
        r"(?:job\s*title|role|position)\s*[:|-]\s*(.+)",
        r"(?:we are hiring for|opening for)\s+(.+)",
    ])

    required_skills: list[str] = []
    skills_match = re.search(r"(?:required|mandatory)\s+skills?\s*[:|-]\s*([^\n]+)", normalized, flags=re.I)
    if skills_match:
        required_skills = [item.strip(" -") for item in re.split(r"[,;/]", skills_match.group(1)) if item.strip(" -")]

    cutoffs = _percent_cutoffs(normalized)

    active_backlogs: int | None = None
    total_backlogs: int | None = None
    no_arrears = re.search(r"(?:no|zero|without)\s+(?:history\s+of\s+)?(?:active\s+)?(?:arrears?|backlogs?)", normalized, flags=re.I)
    if no_arrears:
        active_backlogs = 0
        total_backlogs = 0
    else:
        active_match = re.search(r"(?:active|current)\s+(?:arrears?|backlogs?)[^\d]*(\d+)\s*(?:maximum|max)?", normalized, flags=re.I)
        total_match = re.search(r"(?:total|history of|no of)\s+(?:arrears?|backlogs?)[^\d]*(\d+)\s*(?:maximum|max)?", normalized, flags=re.I)
        if active_match:
            active_backlogs = int(active_match.group(1))
        if total_match:
            total_backlogs = int(total_match.group(1))

    departments: list[str] = []
    department_match = re.search(r"(?:eligible|allowed)?\s*departments?\s*[:|-]\s*([^\n]+)", normalized, flags=re.I)
    if department_match:
        departments = [item.strip(" -") for item in re.split(r"[,;/&]", department_match.group(1)) if item.strip(" -")]

    batches: list[str] = []
    batch_list_match = re.search(r"(?:eligible|allowed)\s+batches?\s*[:|-]\s*([^\n]+)", normalized, flags=re.I)
    if batch_list_match:
        batches = [item.strip(" -") for item in re.split(r"[,;/&]", batch_list_match.group(1)) if item.strip(" -")]

    target_batch_text = re.sub(
        r"(?:eligible|allowed)\s+batches?\s*[:|-]\s*[^\n]+",
        "",
        normalized,
        flags=re.I,
    )
    batch_match = re.search(
        r"(?:target\s+batch|graduating\s+(?:class|year)|batch)[^\d]*(20\d{2})",
        target_batch_text,
        flags=re.I,
    )
    target_batch = int(batch_match.group(1)) if batch_match else None

    unplaced = bool(re.search(r"(?:unplaced\s+(?:students?|candidates?)\s+only|only\s+unplaced)", normalized, flags=re.I))
    exceptions: list[str] = []
    exception_match = re.search(r"(?:exceptions?|allowed placed companies?|placed company exceptions?|except(?: placed company)?)\s*[:|-]\s*([^\n]+)", normalized, flags=re.I)
    if exception_match:
        exceptions = [item.strip(" -") for item in re.split(r"[,;/&]", exception_match.group(1)) if item.strip(" -")]

    return ExtractedCriteria(
        company_name=company,
        role_title=role,
        jd_text=normalized,
        required_skills=required_skills,
        min_tenth_percent=cutoffs["tenth"],
        min_twelfth_percent=cutoffs["twelfth"],
        min_diploma_percent=cutoffs["diploma"],
        min_ug_cgpa=cutoffs["cgpa"],
        max_active_backlogs=active_backlogs,
        max_total_backlogs=total_backlogs,
        allowed_departments=departments,
        allowed_batches=batches,
        target_batch_year=target_batch,
        unplaced_only=unplaced,
        allowed_placed_companies=exceptions,
    )
