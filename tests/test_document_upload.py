import socket
import struct
import threading

import pytest

from app.services.document_upload import (
    MalwareDetected,
    MalwareScannerUnavailable,
    scan_with_clamav,
)


def _read_exact(connection: socket.socket, size: int) -> bytes:
    parts = bytearray()
    while len(parts) < size:
        block = connection.recv(size - len(parts))
        if not block:
            raise ConnectionError("ClamAV client closed the stream early.")
        parts.extend(block)
    return bytes(parts)


def _fake_clamd(monkeypatch, response: bytes, *, fragmented: bool = False):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    host, port = listener.getsockname()
    received = bytearray()
    errors = []

    def serve():
        try:
            connection, _address = listener.accept()
            with connection:
                command = bytearray()
                while not command.endswith(b"\0"):
                    command.extend(connection.recv(1))
                assert command == b"zINSTREAM\0"
                while True:
                    length = struct.unpack("!I", _read_exact(connection, 4))[0]
                    if length == 0:
                        break
                    received.extend(_read_exact(connection, length))
                if fragmented:
                    for byte in response:
                        connection.sendall(bytes([byte]))
                else:
                    connection.sendall(response)
        except Exception as exc:
            errors.append(exc)
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    monkeypatch.setenv("CLAMAV_HOST", host)
    monkeypatch.setenv("CLAMAV_PORT", str(port))
    return thread, received, errors


def test_clamav_instream_protocol_accepts_clean_file(monkeypatch):
    thread, received, errors = _fake_clamd(monkeypatch, b"stream: OK\0")
    scan_with_clamav(b"small test file")
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert not errors
    assert received == b"small test file"


def test_clamav_instream_protocol_rejects_detected_malware(monkeypatch):
    thread, received, errors = _fake_clamd(monkeypatch, b"stream: Eicar-Test-Signature FOUND\0")
    with pytest.raises(MalwareDetected):
        scan_with_clamav(b"malicious sample")
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert not errors
    assert received == b"malicious sample"


def test_clamav_missing_configuration_fails_closed(monkeypatch):
    monkeypatch.setenv("CLAMAV_HOST", "")
    with pytest.raises(MalwareScannerUnavailable):
        scan_with_clamav(b"unscanned file")


def _minimal_docx(*, relationships: bytes = b"") -> bytes:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        archive.writestr(
            "word/document.xml",
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            b'<w:body><w:p><w:r><w:t>Safe text</w:t></w:r></w:p></w:body></w:document>',
        )
        if relationships:
            archive.writestr("word/_rels/document.xml.rels", relationships)
    return buffer.getvalue()


def test_docx_rejects_external_relationship_even_with_xml_whitespace():
    from app.services.document_upload import UploadValidationError, validate_and_extract

    relationships = (
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject" '
        b'Target = "https://example.invalid/payload" TargetMode = "External"/>'
        b'</Relationships>'
    )
    with pytest.raises(UploadValidationError, match="External DOCX relationships"):
        validate_and_extract(
            "external.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            _minimal_docx(relationships=relationships),
        )


def test_docx_accepts_internal_relationships():
    from app.services.document_upload import validate_and_extract

    relationships = (
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        b'Target="styles.xml"/>'
        b'</Relationships>'
    )
    filename, media_type, extracted = validate_and_extract(
        "internal.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        _minimal_docx(relationships=relationships),
    )
    assert filename == "internal.docx"
    assert media_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert extracted == "Safe text"


def test_clamav_fragmented_response_is_read_until_terminator(monkeypatch):
    thread, received, errors = _fake_clamd(monkeypatch, b"stream: OK\0", fragmented=True)
    scan_with_clamav(b"fragmented response sample")
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert not errors
    assert received == b"fragmented response sample"


def test_clamav_malformed_not_ok_status_fails_closed(monkeypatch):
    _fake_clamd(monkeypatch, b"stream: NOT OK\0")
    with pytest.raises(MalwareScannerUnavailable):
        scan_with_clamav(b"scanner returned an invalid status")



def test_pdf_page_text_is_separated_by_real_newlines(monkeypatch):
    from types import SimpleNamespace

    from app.services import document_upload

    class FakeReader:
        is_encrypted = False
        pages = [
            SimpleNamespace(extract_text=lambda: "first page"),
            SimpleNamespace(extract_text=lambda: "second page"),
        ]

    monkeypatch.setattr(document_upload, "PdfReader", lambda *_args, **_kwargs: FakeReader())
    _filename, _media_type, extracted = document_upload.validate_and_extract(
        "pages.pdf", "application/pdf", b"%PDF-1.4 synthetic fixture"
    )
    assert extracted == "first page\\nsecond page"
