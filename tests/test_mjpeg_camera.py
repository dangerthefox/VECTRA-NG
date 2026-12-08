from __future__ import annotations

import time
from typing import Any

from vectra.cameras.mjpeg import MjpegCameraSource


class FakeNumpy:
    uint8 = "uint8"

    def frombuffer(self, payload: bytes, dtype: Any) -> bytes:
        return payload


class FakeCV2:
    IMREAD_COLOR = 1

    def imdecode(self, payload: bytes, flags: int) -> dict[str, bytes]:
        return {"jpeg": payload}


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.read_count = 0

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int) -> bytes:
        self.read_count += 1
        if self.read_count == 1:
            return self.payload
        return b""


def test_mjpeg_source_extracts_jpeg_and_keeps_latest_frame(monkeypatch: Any) -> None:
    import vectra.cameras.mjpeg as mjpeg_module

    response = FakeResponse(
        b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        b"\xff\xd8first\xff\xd9"
        b"\r\n--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        b"\xff\xd8latest\xff\xd9"
    )
    monkeypatch.setattr(mjpeg_module, "urlopen", lambda *args, **kwargs: response)
    source = MjpegCameraSource(
        "ipcam",
        "http://127.0.0.1:8080/video",
        cv2_module=FakeCV2(),
        numpy_module=FakeNumpy(),
        queue_size=1,
    )
    source.open()

    frame = None
    for _ in range(100):
        try:
            frame = source.read()
        except Exception:
            break
        if frame is not None:
            break
        time.sleep(0.005)

    source.close()
    assert frame is not None
    assert frame.image == {"jpeg": b"\xff\xd8latest\xff\xd9"}


def test_certificate_approval_requires_exact_displayed_fingerprint() -> None:
    source = MjpegCameraSource("securecam", "https://127.0.0.1:8443/video")
    fingerprint = "A" * 64
    source._pending_fingerprint = fingerprint

    assert source.approve_certificate("B" * 64) is False
    assert source.approve_certificate(fingerprint) is True
    assert source._approved_fingerprint == fingerprint


def test_certificate_rejection_requires_exact_displayed_fingerprint() -> None:
    source = MjpegCameraSource("securecam", "https://127.0.0.1:8443/video")
    fingerprint = "C" * 64
    source._pending_fingerprint = fingerprint

    assert source.reject_certificate("D" * 64) is False
    assert source.reject_certificate(fingerprint) is True
