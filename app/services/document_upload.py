"""Safe document upload validation, text extraction, and fail-closed malware scanning."""
from __future__ import annotations

import io
import os
import socket
import struct
import zipfile
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath

from pypdf import PdfReader


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_EXTRACTED_TEXT = 100_000
MAX_PDF_PAGES = 250
MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024


class UploadValidationError(ValueError):
    pass


class MalwareDetected(RuntimeError):
    pass


class MalwareScannerUnavailable(RuntimeError):
    pass


def scan_with_clamav(data: bytes) -> None:
    host = os.getenv("CLAMAV_HOST", "").strip()
    if not host:
        raise MalwareScannerUnavailable("ClamAV is not configured; upload is blocked.")
    try:
        port = int(os.getenv("CLAMAV_PORT", "3310"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid ClamAV port.")
        with socket.create_connection((host, port), timeout=5) as connection:
            connection.settimeout(10)
            connection.sendall(b"zINSTREAM\0")
            for offset in range(0, len(data), 64 * 1024):
                block = data[offset : offset + 64 * 1024]
                connection.sendall(struct.pack("!I", len(block)) + block)
            connection.sendall(struct.pack("!I", 0))
            response_bytes = bytearray()
            while len(response_bytes) < 1024:
                block = connection.recv(min(256, 1024 - len(response_bytes)))
                if not block:
                    break
                response_bytes.extend(block)
                if b"\0" in block:
                    break
            if b"\0" not in response_bytes:
                raise MalwareScannerUnavailable("Malware scanner response was incomplete.")
            response = bytes(response_bytes).split(b"\0", 1)[0].decode("utf-8", "replace")
    except Exception as exc:
        raise MalwareScannerUnavailable("Malware scanner is unavailable; upload is blocked.") from exc
    response = response.strip()
    if response == "stream: OK":
        return
    if response.startswith("stream: ") and response.endswith(" FOUND"):
        raise MalwareDetected("Malware was detected; upload rejected.")
    raise MalwareScannerUnavailable("Malware scanner returned an invalid response; upload is blocked.")


def _safe_filename(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/")
    name = PurePosixPath(raw).name
    if not name or name in {".", ".."} or len(name) > 255:
        raise UploadValidationError("Invalid file name.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise UploadValidationError("Invalid file name.")
    return name


def _check_declared_type(declared: str | None, expected: str) -> None:
    normalized = declared.split(";", 1)[0].strip().lower() if declared else None
    if normalized and normalized not in {expected, "application/octet-stream"}:
        raise UploadValidationError("File content does not match the declared media type.")


def _extract_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [item.filename for item in entries]
            normalized_names = [name.replace("\\", "/").casefold() for name in names]
            if len(set(normalized_names)) != len(normalized_names):
                raise UploadValidationError("DOCX archive contains duplicate or ambiguous entry names.")
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise UploadValidationError("DOCX archive is missing required Office document parts.")
            if len(entries) > MAX_ZIP_ENTRIES:
                raise UploadValidationError("DOCX archive contains too many entries.")
            total = sum(item.file_size for item in entries)
            if total > MAX_ZIP_UNCOMPRESSED:
                raise UploadValidationError("DOCX archive expands beyond the permitted size.")
            for item in entries:
                path = PurePosixPath(item.filename)
                if (
                    path.is_absolute()
                    or "\\" in item.filename
                    or ".." in path.parts
                    or item.file_size > MAX_ZIP_UNCOMPRESSED
                ):
                    raise UploadValidationError("DOCX archive contains an unsafe entry.")
                if item.compress_size and item.file_size / item.compress_size > 100:
                    raise UploadValidationError("DOCX archive compression ratio is unsafe.")
                if "vbaproject.bin" in item.filename.lower():
                    raise UploadValidationError("Macro-enabled documents are not accepted.")
                if item.filename.endswith(".rels"):
                    rels = archive.read(item)
                    if b"<!DOCTYPE" in rels.upper() or b"<!ENTITY" in rels.upper():
                        raise UploadValidationError("DOCX XML declarations are not accepted.")
                    try:
                        rels_root = ET.fromstring(rels)
                    except ET.ParseError as exc:
                        raise UploadValidationError("Invalid DOCX relationships XML.") from exc
                    for relationship in rels_root.iter():
                        for attribute, value in relationship.attrib.items():
                            if attribute.rsplit("}", 1)[-1].lower() == "targetmode" and value.strip().lower() == "external":
                                raise UploadValidationError("External DOCX relationships are not accepted.")
            if archive.testzip() is not None:
                raise UploadValidationError("DOCX archive failed integrity validation.")
            xml = archive.read("word/document.xml")
    except UploadValidationError:
        raise
    except Exception as exc:
        raise UploadValidationError("Invalid DOCX archive.") from exc
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise UploadValidationError("DOCX XML declarations are not accepted.")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise UploadValidationError("Invalid DOCX document XML.") from exc
    return " ".join(node.text or "" for node in root.iter() if node.tag.endswith("}t"))


def validate_and_extract(filename: str | None, declared_type: str | None, data: bytes) -> tuple[str, str, str]:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise UploadValidationError("File must be between 1 byte and 10 MB.")
    safe_name = _safe_filename(filename)
    extension = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if extension == "pdf":
        media_type = "application/pdf"
        _check_declared_type(declared_type, media_type)
        if not data.startswith(b"%PDF-"):
            raise UploadValidationError("Invalid PDF signature.")
        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise UploadValidationError("Encrypted PDFs are not accepted.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise UploadValidationError("PDF contains too many pages.")
            text = "\\n".join(page.extract_text() or "" for page in reader.pages)
        except UploadValidationError:
            raise
        except Exception as exc:
            raise UploadValidationError("PDF could not be safely parsed.") from exc
    elif extension == "docx":
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        _check_declared_type(declared_type, media_type)
        if not data.startswith(b"PK\x03\x04"):
            raise UploadValidationError("Invalid DOCX signature.")
        text = _extract_docx(data)
    elif extension == "txt":
        media_type = "text/plain"
        _check_declared_type(declared_type, media_type)
        try:
            text = data.decode("utf-8-sig", "strict")
        except UnicodeDecodeError as exc:
            raise UploadValidationError("TXT files must use UTF-8 encoding.") from exc
        if "\x00" in text or any(ord(ch) < 32 and ch not in "\t\n\r" for ch in text):
            raise UploadValidationError("TXT contains binary or unsupported control characters.")
    else:
        raise UploadValidationError("Only PDF, DOCX, and TXT files are accepted.")
    text = text.strip()
    if not text:
        raise UploadValidationError("No readable text was found in the uploaded file.")
    if len(text) > MAX_EXTRACTED_TEXT:
        raise UploadValidationError("Extracted text exceeds the 100,000 character limit.")
    return safe_name, media_type, text
