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


def _fake_clamd(monkeypatch, response: bytes):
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
                while not command.endswith(b"\\0"):
                    command.extend(connection.recv(1))
                assert command == b"zINSTREAM\\0"
                while True:
                    length = struct.unpack("!I", _read_exact(connection, 4))[0]
                    if length == 0:
                        break
                    received.extend(_read_exact(connection, length))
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
    thread, received, errors = _fake_clamd(monkeypatch, b"stream: OK\\0")
    scan_with_clamav(b"small test file")
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert not errors
    assert received == b"small test file"


def test_clamav_instream_protocol_rejects_detected_malware(monkeypatch):
    thread, received, errors = _fake_clamd(monkeypatch, b"stream: Eicar-Test-Signature FOUND\\0")
    with pytest.raises(MalwareDetected):
        scan_with_clamav(b"malicious sample")
    thread.join(timeout=3)
    assert not thread.is_alive()
    assert not errors
    assert received == b"malicious sample"


def test_clamav_missing_configuration_fails_closed(monkeypatch):
    monkeypatch.delenv("CLAMAV_HOST", raising=False)
    with pytest.raises(MalwareScannerUnavailable):
        scan_with_clamav(b"unscanned file")
