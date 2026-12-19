"""Small sample files whose bytes really are what their names claim (or deliberately are not)."""

import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile


def pdf_bytes(size: int = 64) -> bytes:
    return (b"%PDF-1.4\n" + b"0" * size)[: max(size, 9)]


def png_bytes() -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def jpeg_bytes() -> bytes:
    return b"\xff\xd8\xff\xe0" + b"\x00" * 32


def zip_bytes(names) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "<x/>")
    return buffer.getvalue()


def docx_bytes() -> bytes:
    return zip_bytes(["[Content_Types].xml", "word/document.xml"])


def xlsx_bytes() -> bytes:
    return zip_bytes(["[Content_Types].xml", "xl/workbook.xml"])


def upload_file(name: str = "Proposal.pdf", content: bytes | None = None, content_type: str = "application/pdf"):
    return SimpleUploadedFile(name, pdf_bytes() if content is None else content, content_type=content_type)
