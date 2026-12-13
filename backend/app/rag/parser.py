from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.errors import AppError

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "application/octet-stream",
}
MAX_PDF_PAGES = 200


@dataclass(frozen=True)
class ParsedPage:
    page: int
    text: str


@dataclass(frozen=True)
class ParsedDocument:
    safe_filename: str
    content_type: str
    byte_size: int
    content_sha256: str
    pages: list[ParsedPage]


def sanitize_filename(raw_name: str | None) -> str:
    base = Path(raw_name or "document.txt").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:120] or "document.txt"


def parse_uploaded_document(
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    max_bytes: int,
) -> ParsedDocument:
    byte_size = len(raw_bytes)
    if byte_size == 0:
        raise AppError(400, "empty_document", "Uploaded file is empty")
    if byte_size > max_bytes:
        raise AppError(
            413,
            "file_too_large",
            f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes",
        )

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    ctype = (content_type or "application/octet-stream").split(";")[0].strip().lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise AppError(
            400,
            "unsupported_file_type",
            "Only PDF (.pdf) and plain text (.txt, .md) files are allowed",
        )
    if ctype and ctype not in ALLOWED_CONTENT_TYPES:
        raise AppError(
            400,
            "unsupported_file_type",
            f"Unsupported content type '{ctype}'; only PDF and plain text are allowed",
        )

    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    if ext == ".pdf" or ctype == "application/pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise AppError(
                400,
                "invalid_pdf",
                "File does not appear to be a valid PDF document",
            )
        pages = _extract_pdf_pages(raw_bytes)
        normalized_ctype = "application/pdf"
    else:
        if b"\x00" in raw_bytes:
            raise AppError(
                400,
                "invalid_text_file",
                "Binary NUL bytes are not allowed in text uploads",
            )
        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError(
                400,
                "invalid_text_encoding",
                "Text files must be valid UTF-8",
            ) from exc
        raw_pages = decoded.split("\x0c")
        pages = [
            ParsedPage(page=idx, text=page_text.strip())
            for idx, page_text in enumerate(raw_pages, start=1)
            if page_text.strip()
        ]
        normalized_ctype = "text/markdown" if ext == ".md" else "text/plain"

    if not pages:
        raise AppError(
            400,
            "empty_document",
            "No extractable text found in uploaded document",
        )

    return ParsedDocument(
        safe_filename=safe_name,
        content_type=normalized_ctype,
        byte_size=byte_size,
        content_sha256=sha256_hex,
        pages=pages,
    )


def _extract_pdf_pages(raw_bytes: bytes) -> list[ParsedPage]:
    try:
        reader = PdfReader(io.BytesIO(raw_bytes), strict=False)
    except (PdfReadError, Exception) as exc:
        raise AppError(400, "invalid_pdf", "Could not parse uploaded PDF") from exc

    if reader.is_encrypted:
        raise AppError(
            400,
            "encrypted_pdf_not_supported",
            "Encrypted or password-protected PDFs are not supported",
        )

    if len(reader.pages) > MAX_PDF_PAGES:
        raise AppError(
            400,
            "pdf_too_many_pages",
            f"PDF exceeds maximum supported page count ({MAX_PDF_PAGES})",
        )

    pages: list[ParsedPage] = []
    for page_num, page_obj in enumerate(reader.pages, start=1):
        try:
            extracted = (page_obj.extract_text() or "").strip()
        except Exception as exc:
            raise AppError(
                400, "invalid_pdf", f"Failed reading text on page {page_num}"
            ) from exc
        if extracted:
            pages.append(ParsedPage(page=page_num, text=extracted))
    return pages
