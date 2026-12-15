import io
import re
import uuid
from pathlib import Path

import pymupdf as fitz
import pytesseract
from PIL import Image

from app.core.config import settings


def validate_pdf_magic(content: bytes) -> bool:
    return content.startswith(b"%PDF-")


def safe_pdf_filename(filename: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename or "resume").name).strip(".-")
    stem = stem[:180] or "resume"
    if not stem.lower().endswith(".pdf"):
        stem += ".pdf"
    return stem


def save_resume_pdf(content: bytes, original_filename: str) -> tuple[Path, str]:
    if not validate_pdf_magic(content):
        raise ValueError("The uploaded file is not a valid PDF")

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"PDF exceeds the {settings.max_upload_mb} MB upload limit")

    resume_dir = Path(settings.upload_dir) / "resumes"
    resume_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    stored_path = resume_dir / stored_name
    stored_path.write_bytes(content)
    return stored_path, safe_pdf_filename(original_filename)


def extract_pdf_text(content: bytes) -> str:
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as error:
        raise ValueError("The uploaded PDF could not be opened") from error

    try:
        text_parts: list[str] = []
        for page in document:
            page_text = page.get_text("text").strip()
            if len(page_text) >= 40:
                text_parts.append(page_text)
                continue

            try:
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                image = Image.open(io.BytesIO(pixmap.tobytes("png")))
                if ocr_text := pytesseract.image_to_string(image).strip():
                    text_parts.append(ocr_text)
            except (OSError, RuntimeError, pytesseract.TesseractNotFoundError):
                if page_text:
                    text_parts.append(page_text)
        return "\n\n".join(text_parts).strip()
    finally:
        document.close()
