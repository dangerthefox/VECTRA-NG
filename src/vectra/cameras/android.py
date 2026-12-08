from __future__ import annotations

import json
import socket
import struct
import time
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread, current_thread
from typing import Any

from vectra.cameras.base import (
    CameraDevice,
    CameraFrame,
    CameraNotRunningError,
    CameraSource,
    CameraUnavailableError,
)
from vectra.cameras.manager import CameraManager


class NetworkCameraSource(CameraSource):
    """CameraSource-compatible queue for JPEG frames arriving over TCP."""

    def __init__(
        self,
        device_id: str,
        name: str,
        *,
        queue_size: int = 2,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
    ) -> None:
        if queue_size < 1:
            raise ValueError("queue_size must be positive.")
        self._device = CameraDevice(device_id, name, "android")
        self._frames: Queue[tuple[int, int, int, bool, bytes]] = Queue(maxsize=queue_size)
        self._cv2 = cv2_module
        self._numpy = numpy_module
        self._open = False
        self._connected = True
        self._dropped_frames = 0
        self._lock = Lock()

    @property
    def device(self) -> CameraDevice:
        return self._device

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._open and self._connected

    @property
    def dropped_frames(self) -> int:
        with self._lock:
            return self._dropped_frames

    def open(self) -> None:
        with self._lock:
            if not self._connected:
                raise CameraUnavailableError(
                    f"Android camera '{self.device.device_id}' is disconnected."
                )
            self._open = True

    def push_jpeg(
        self,
        sequence: int,
        payload: bytes,
        rotation_degrees: int = 0,
        mirror_horizontal: bool = False,
    ) -> None:
        if rotation_degrees not in (0, 90, 180, 270):
            raise ValueError("rotation_degrees must be 0, 90, 180, or 270.")
        item = (sequence, time.monotonic_ns(), rotation_degrees, mirror_horizontal, payload)
        try:
            self._frames.put_nowait(item)
        except Full:
            try:
                self._frames.get_nowait()
            except Empty:
                pass
            with self._lock:
                self._dropped_frames += 1
            self._frames.put_nowait(item)

    def read(self) -> CameraFrame | None:
        if not self.is_open:
            raise CameraNotRunningError(
                f"Android camera '{self.device.device_id}' is not running."
            )
        try:
            (
                sequence,
                timestamp_ns,
                rotation_degrees,
                mirror_horizontal,
                payload,
            ) = self._frames.get_nowait()
        except Empty:
            return None

        cv2, np = self._get_decode_modules()
        encoded = np.frombuffer(payload, dtype=np.uint8)
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if image is None:
            return None
        if rotation_degrees:
            rotation_codes = {
                90: cv2.ROTATE_90_CLOCKWISE,
                180: cv2.ROTATE_180,
                270: cv2.ROTATE_90_COUNTERCLOCKWISE,
            }
            image = cv2.rotate(image, rotation_codes[rotation_degrees])
        if mirror_horizontal:
            image = cv2.flip(image, 1)
        return CameraFrame(
            camera_id=self.device.device_id,
            sequence=sequence,
            timestamp_ns=timestamp_ns,
            image=image,
            rotation_degrees=0,
        )

    def close(self) -> None:
        with self._lock:
            self._open = False

    def disconnect(self) -> None:
        with self._lock:
            self._connected = False
            self._open = False

    def _get_decode_modules(self) -> tuple[Any, Any]:
        if self._cv2 is None:
            try:
                import cv2  # type: ignore[import-not-found]
            except ImportError as exc:
                raise CameraUnavailableError(
                    "OpenCV is required to decode Android camera JPEG frames."
                ) from exc
            self._cv2 = cv2
        if self._numpy is None:
            try:
                import numpy as np
            except ImportError as exc:
                raise CameraUnavailableError(
                    "NumPy is required to decode Android camera JPEG frames."
                ) from exc
            self._numpy = np
        return self._cv2, self._numpy


class AndroidCameraHub:
    """TCP receiver for Android JPEG camera streams using protocol version 1.

    Handshake: one JSON line with type=hello and a unique device_id.
    Frame: 4-byte big-endian JSON-header length, JSON header, then JPEG payload.
    """

    PROTOCOL_VERSION = 1
    MAX_HEADER_BYTES = 4096

    def __init__(
        self,
        camera_manager: CameraManager,
        *,
        host: str = "0.0.0.0",
        port: int = 8765,
        auth_token: str | None = None,
        max_payload_bytes: int = 16 * 1024 * 1024,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
    ) -> None:
        if not 0 <= port <= 65535:
            raise ValueError("Port must be between 0 and 65535.")
        if max_payload_bytes < 1:
            raise ValueError("max_payload_bytes must be positive.")
        self._manager = camera_manager
        self.host = host
        self.port = port
        self.auth_token = auth_token
        self.max_payload_bytes = max_payload_bytes
        self._cv2 = cv2_module
        self._numpy = numpy_module
        self._stop_event = Event()
        self._lock = Lock()
        self._listener: socket.socket | None = None
        self._accept_thread: Thread | None = None
        self._clients: dict[socket.socket, NetworkCameraSource] = {}
        self._sources: dict[str, NetworkCameraSource] = {}
        self._threads: set[Thread] = set()

    @property
    def is_running(self) -> bool:
        return self._listener is not None

    @property
    def bound_port(self) -> int:
        if self._listener is None:
            return self.port
        return int(self._listener.getsockname()[1])

    @property
    def connected_camera_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._sources))

    def start(self) -> None:
        if self._listener is not None:
            return
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((self.host, self.port))
            listener.listen()
            listener.settimeout(0.5)
        except OSError:
            listener.close()
            raise
        self._listener = listener
        self._stop_event.clear()
        self._accept_thread = Thread(
            target=self._accept_loop,
            name="vectra-android-camera-accept",
            daemon=True,
        )
        self._accept_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        listener = self._listener
        self._listener = None
        if listener is not None:
            listener.close()
        with self._lock:
            clients = tuple(self._clients)
            threads = tuple(self._threads)
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            client.close()
        accept_thread = self._accept_thread
        if accept_thread is not None and accept_thread is not current_thread():
            accept_thread.join(timeout=2.0)
        for thread in threads:
            if thread is not current_thread():
                thread.join(timeout=2.0)
        self._accept_thread = None

    def _accept_loop(self) -> None:
        while not self._stop_event.is_set():
            listener = self._listener
            if listener is None:
                break
            try:
                client, _address = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            client.settimeout(2.0)
            thread = Thread(
                target=self._handle_client,
                args=(client,),
                name="vectra-android-camera-client",
                daemon=True,
            )
            with self._lock:
                self._threads.add(thread)
            thread.start()

    def _handle_client(self, client: socket.socket) -> None:
        device_id: str | None = None
        source: NetworkCameraSource | None = None
        registered = False
        try:
            hello = json.loads(self._receive_line(client))
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                raise ValueError("Expected Android camera hello handshake.")
            if int(hello.get("protocol_version", 0)) != self.PROTOCOL_VERSION:
                raise ValueError("Unsupported Android camera protocol version.")
            if self.auth_token is not None and hello.get("token") != self.auth_token:
                raise ValueError("Android camera authentication failed.")
            device_id = str(hello.get("device_id", "")).strip()
            if not device_id or len(device_id) > 64 or any(
                character not in "abcdefghijklmnopqrstuvwxyz"
                "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
                for character in device_id
            ):
                raise ValueError("Invalid Android camera device_id.")
            name = str(hello.get("name") or device_id)
            source = NetworkCameraSource(
                device_id,
                name,
                cv2_module=self._cv2,
                numpy_module=self._numpy,
            )
            with self._lock:
                if device_id in self._sources:
                    raise ValueError(f"Android camera '{device_id}' is already connected.")
                self._manager.register(source)
                self._sources[device_id] = source
                self._clients[client] = source
                registered = True

            client.sendall(
                json.dumps(
                    {"type": "ready", "protocol_version": self.PROTOCOL_VERSION}
                ).encode("utf-8")
                + b"\n"
            )
            while not self._stop_event.is_set():
                header_length_bytes = self._receive_exact(client, 4)
                header_length = struct.unpack(">I", header_length_bytes)[0]
                if not 1 <= header_length <= self.MAX_HEADER_BYTES:
                    raise ValueError("Android frame header length is invalid.")
                header = json.loads(self._receive_exact(client, header_length))
                if not isinstance(header, dict):
                    raise ValueError("Android frame header must be a JSON object.")
                encoding = header.get("encoding", "jpeg")
                if not isinstance(encoding, str) or encoding.lower() not in ("jpeg", "jpg"):
                    raise ValueError("Only JPEG Android camera frames are supported.")
                payload_size = int(header["payload_size"])
                if not 1 <= payload_size <= self.max_payload_bytes:
                    raise ValueError("Android frame payload size is invalid.")
                sequence = int(header["sequence"])
                if sequence < 0:
                    raise ValueError("Android frame sequence cannot be negative.")
                rotation_degrees = int(header.get("rotation_degrees", 0))
                mirror_horizontal = bool(header.get("mirror_horizontal", False))
                payload = self._receive_exact(client, payload_size)
                source.push_jpeg(sequence, payload, rotation_degrees, mirror_horizontal)
        except (ConnectionError, OSError, ValueError, KeyError, TypeError):
            pass
        finally:
            if source is not None:
                source.disconnect()
            if registered and device_id is not None:
                with self._lock:
                    self._sources.pop(device_id, None)
                    self._clients.pop(client, None)
                try:
                    self._manager.unregister(device_id)
                except KeyError:
                    pass
            client.close()
            with self._lock:
                self._threads.discard(current_thread())

    def _receive_line(self, client: socket.socket, limit: int = 4096) -> bytes:
        data = bytearray()
        while len(data) < limit:
            chunk = client.recv(1)
            if not chunk:
                raise ConnectionError("Android camera disconnected during handshake.")
            if chunk == b"\n":
                return bytes(data)
            data.extend(chunk)
        raise ValueError("Android camera handshake line is too long.")

    def _receive_exact(self, client: socket.socket, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            try:
                chunk = client.recv(size - len(data))
            except TimeoutError:
                if self._stop_event.is_set():
                    raise ConnectionError("Android camera hub is stopping.") from None
                continue
            if not chunk:
                raise ConnectionError("Android camera disconnected during frame.")
            data.extend(chunk)
        return bytes(data)
