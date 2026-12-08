from __future__ import annotations

import base64
import hashlib
import socket
import ssl
import time
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread, current_thread
from typing import Any
from urllib.parse import urlsplit
from urllib.error import URLError
from urllib.request import Request, urlopen

from vectra.cameras.base import (
    CameraDevice,
    CameraFrame,
    CameraNotRunningError,
    CameraSource,
    CameraUnavailableError,
)


def certificate_sha256(url: str, timeout: float = 5.0) -> str:
    """Read a server certificate without trusting it and return its SHA-256 pin."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("A valid HTTPS URL is required to inspect a TLS certificate.")
    port = parsed.port or 443
    context = ssl._create_unverified_context()
    with socket.create_connection((parsed.hostname, port), timeout=timeout) as raw_socket:
        with context.wrap_socket(raw_socket, server_hostname=parsed.hostname) as tls_socket:
            certificate = tls_socket.getpeercert(binary_form=True)
    return hashlib.sha256(certificate).hexdigest().upper()


def _response_certificate_sha256(response: Any) -> str:
    """Extract the peer certificate from urllib's HTTPS response socket."""
    candidates = (
        getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None),
        getattr(getattr(getattr(response, "fp", None), "raw", None), "_connection", None),
    )
    for candidate in candidates:
        sock = getattr(candidate, "sock", candidate)
        if sock is not None and hasattr(sock, "getpeercert"):
            certificate = sock.getpeercert(binary_form=True)
            if certificate:
                return hashlib.sha256(certificate).hexdigest().upper()
    raise CameraUnavailableError(
        "Could not inspect the HTTPS peer certificate; refusing an unverified connection."
    )


class MjpegCameraSource(CameraSource):
    """Low-latency HTTP MJPEG source with explicit SHA-256 TLS certificate approval."""

    def __init__(
        self,
        device_id: str,
        url: str,
        *,
        name: str | None = None,
        username: str = "",
        password: str = "",
        queue_size: int = 2,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        if not device_id.strip() or not url.lower().startswith(("http://", "https://")):
            raise ValueError("A camera ID and HTTP(S) MJPEG URL are required.")
        self._device = CameraDevice(device_id, name or device_id, "mjpeg")
        self.url = url
        self.username = username
        self.password = password
        self._cv2 = cv2_module
        self._numpy = numpy_module
        self._timeout = timeout_seconds
        self._frames: Queue[CameraFrame] = Queue(maxsize=max(1, queue_size))
        self._stop = Event()
        self._trust_decision = Event()
        self._lock = Lock()
        self._thread: Thread | None = None
        self._open = False
        self._error = ""
        self._pending_fingerprint: str | None = None
        self._approved_fingerprint: str | None = None
        self._rejected = False
        self._dropped_frames = 0

    @property
    def dropped_frames(self) -> int:
        return self._dropped_frames

    @property
    def device(self) -> CameraDevice:
        return self._device

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open

    @property
    def error(self) -> str:
        return self._error

    @property
    def pending_certificate_fingerprint(self) -> str | None:
        return self._pending_fingerprint

    def approve_certificate(self, fingerprint: str) -> bool:
        """Approve only the exact fingerprint currently awaiting user confirmation."""
        if fingerprint != self._pending_fingerprint:
            return False
        self._approved_fingerprint = fingerprint
        self._rejected = False
        self._trust_decision.set()
        return True

    def reject_certificate(self, fingerprint: str) -> bool:
        if fingerprint != self._pending_fingerprint:
            return False
        self._rejected = True
        self._trust_decision.set()
        return True

    def open(self) -> None:
        with self._lock:
            if self._open:
                return
            self._stop.clear()
            self._trust_decision.clear()
            self._open = True
            self._error = ""
            self._pending_fingerprint = None
            self._rejected = False
            self._thread = Thread(
                target=self._reader,
                name=f"mjpeg-{self.device.device_id}",
                daemon=True,
            )
            self._thread.start()

    def _reader(self) -> None:
        sequence = 0
        request = Request(self.url, headers={"User-Agent": "VECTRA-NG/1.0"})
        if self.username:
            token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
            request.add_header("Authorization", f"Basic {token}")
        try:
            while not self._stop.is_set():
                try:
                    if self._approved_fingerprint:
                        context = ssl._create_unverified_context()
                        response_context = urlopen(
                            request, timeout=self._timeout, context=context
                        )
                    else:
                        response_context = urlopen(request, timeout=self._timeout)
                    with response_context as response:
                        if self._approved_fingerprint:
                            actual = _response_certificate_sha256(response)
                            if actual != self._approved_fingerprint:
                                raise CameraUnavailableError(
                                    "HTTPS certificate changed after approval. "
                                    f"Expected SHA-256 {self._approved_fingerprint}, got {actual}."
                                )
                        buffer = bytearray()
                        read_chunk = getattr(response, "read1", response.read)
                        while not self._stop.is_set():
                            chunk = read_chunk(8192)
                            if not chunk:
                                raise ConnectionError("MJPEG stream ended.")
                            buffer.extend(chunk)
                            while True:
                                start = buffer.find(b"\\xff\\xd8")
                                if start < 0:
                                    if len(buffer) > 2:
                                        del buffer[:-1]
                                    break
                                end = buffer.find(b"\\xff\\xd9", start + 2)
                                if end < 0:
                                    if start:
                                        del buffer[:start]
                                    if len(buffer) > 8 * 1024 * 1024:
                                        raise ValueError("MJPEG frame exceeded 8 MiB.")
                                    break
                                jpeg = bytes(buffer[start:end + 2])
                                del buffer[:end + 2]
                                sequence += 1
                                cv2, np = self._get_decode_modules()
                                image = cv2.imdecode(
                                    np.frombuffer(jpeg, dtype=np.uint8),
                                    cv2.IMREAD_COLOR,
                                )
                                if image is None:
                                    continue
                                item = CameraFrame(
                                    self.device.device_id,
                                    sequence,
                                    time.monotonic_ns(),
                                    image,
                                )
                                try:
                                    self._frames.put_nowait(item)
                                except Full:
                                    try:
                                        self._frames.get_nowait()
                                    except Empty:
                                        pass
                                    self._dropped_frames += 1
                                    self._frames.put_nowait(item)
                    break
                except URLError as exc:
                    if not isinstance(exc.reason, ssl.SSLCertVerificationError):
                        raise
                    fingerprint = certificate_sha256(self.url, self._timeout)
                    self._pending_fingerprint = fingerprint
                    self._trust_decision.clear()
                    while not self._stop.is_set() and not self._trust_decision.wait(0.1):
                        pass
                    if self._stop.is_set():
                        break
                    if self._rejected or self._approved_fingerprint != fingerprint:
                        self._error = (
                            "Self-signed/untrusted HTTPS certificate was rejected. "
                            f"SHA-256: {fingerprint}"
                        )
                        break
                    self._pending_fingerprint = None
                    continue
        except Exception as exc:
            if not self._stop.is_set():
                self._error = str(exc)
        finally:
            with self._lock:
                self._open = False

    def read(self) -> CameraFrame | None:
        if not self.is_open and self._frames.empty():
            if self._error:
                raise CameraUnavailableError(
                    f" MJPEG camera '{self.device.device_id}': {self._error}".strip()
                )
            raise CameraNotRunningError(f"MJPEG camera '{self.device.device_id}' is not running.")
        try:
            return self._frames.get_nowait()
        except Empty:
            return None

    def _get_decode_modules(self) -> tuple[Any, Any]:
        if self._cv2 is None:
            try:
                import cv2  # type: ignore[import-not-found]
            except ImportError as exc:
                raise CameraUnavailableError(
                    "OpenCV is required to decode MJPEG streams."
                ) from exc
            self._cv2 = cv2
        if self._numpy is None:
            try:
                import numpy as np
            except ImportError as exc:
                raise CameraUnavailableError(
                    "NumPy is required to decode MJPEG streams."
                ) from exc
            self._numpy = np
        return self._cv2, self._numpy

    def close(self) -> None:
        self._stop.set()
        self._trust_decision.set()
        with self._lock:
            thread = self._thread
            self._open = False
        if thread is not None and thread is not current_thread():
            thread.join(timeout=1.0)
        self._thread = None
