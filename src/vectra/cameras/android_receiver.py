from __future__ import annotations

import asyncio
import json
import logging
import struct
import time
from dataclasses import dataclass, field
from typing import Any

from vectra.core.interfaces import VideoFrame
from vectra.core.models import CameraHealth, DeviceStatus

_LOG = logging.getLogger(__name__)
_MAGIC = b"VTRF"
_PREFIX = struct.Struct("!4sI")
_MAX_HEADER_BYTES = 16 * 1024
_DEFAULT_MAX_FRAME_BYTES = 32 * 1024 * 1024


@dataclass(slots=True)
class DeviceRecord:
    device_id: str
    status: DeviceStatus = DeviceStatus.DISCONNECTED
    last_seen_ns: int = 0
    last_frame_ns: int = 0
    frames_received: int = 0
    bytes_received: int = 0
    dropped_frames: int = 0
    reported_fps: float = 0.0
    detail: str = ""
    telemetry: dict[str, Any] = field(default_factory=dict)


class _TelemetryProtocol(asyncio.DatagramProtocol):
    def __init__(self, receiver: AndroidStreamReceiver) -> None:
        self.receiver = receiver

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.receiver.handle_telemetry(data, addr)

    def error_received(self, exc: Exception) -> None:
        _LOG.warning("UDP telemetry socket error: %s", exc)


class AndroidStreamReceiver:
    """Async TCP frame receiver plus UDP device telemetry listener.

    The bounded frame queue deliberately drops the oldest frame under load so
    consumers receive recent camera images rather than accumulating latency.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        tcp_port: int = 8765,
        udp_port: int = 5005,
        *,
        max_frame_bytes: int = _DEFAULT_MAX_FRAME_BYTES,
        queue_size: int = 8,
        device_timeout_s: float = 5.0,
    ) -> None:
        if not 0 <= tcp_port <= 65535 or not 0 <= udp_port <= 65535:
            raise ValueError("Ports must be between 0 and 65535")
        if max_frame_bytes <= 0 or queue_size <= 0 or device_timeout_s <= 0:
            raise ValueError("Frame limit, queue size, and timeout must be positive")
        self.host = host
        self.tcp_port = tcp_port
        self.udp_port = udp_port
        self.max_frame_bytes = max_frame_bytes
        self.device_timeout_s = device_timeout_s
        self.frames: asyncio.Queue[VideoFrame] = asyncio.Queue(maxsize=queue_size)
        self.devices: dict[str, DeviceRecord] = {}
        self._server: asyncio.Server | None = None
        self._udp_transport: asyncio.DatagramTransport | None = None
        self._closed = False
        self._writers: set[asyncio.StreamWriter] = set()

    @property
    def bound_tcp_port(self) -> int:
        if self._server is None or not self._server.sockets:
            return self.tcp_port
        return int(self._server.sockets[0].getsockname()[1])

    @property
    def bound_udp_port(self) -> int:
        if self._udp_transport is None:
            return self.udp_port
        sockname = self._udp_transport.get_extra_info("sockname")
        return int(sockname[1]) if sockname else self.udp_port

    async def start(self) -> None:
        if self._server is not None:
            raise RuntimeError("Receiver is already running")
        self._closed = False
        try:
            self._server = await asyncio.start_server(self._handle_client, self.host, self.tcp_port)
            loop = asyncio.get_running_loop()
            transport, _ = await loop.create_datagram_endpoint(
                lambda: _TelemetryProtocol(self), local_addr=(self.host, self.udp_port)
            )
            self._udp_transport = transport
        except (Exception, asyncio.CancelledError):
            if self._server is not None:
                self._server.close()
                await self._server.wait_closed()
                self._server = None
            if self._udp_transport is not None:
                self._udp_transport.close()
                self._udp_transport = None
            raise
        _LOG.info(
            "Android receiver listening: TCP %s:%d, UDP %s:%d",
            self.host, self.bound_tcp_port, self.host, self.bound_udp_port,
        )

    async def close(self) -> None:
        self._closed = True
        server = self._server
        self._server = None
        if server is not None:
            server.close()

        # Close accepted clients before waiting for the listener to finish;
        # handlers may be blocked waiting for the next frame header.
        active_writers = tuple(self._writers)
        for writer in active_writers:
            writer.close()
        if server is not None:
            await server.wait_closed()
        if active_writers:
            await asyncio.gather(
                *(writer.wait_closed() for writer in active_writers), return_exceptions=True
            )
        self._writers.clear()

        if self._udp_transport is not None:
            self._udp_transport.close()
            self._udp_transport = None
        for record in self.devices.values():
            record.status = DeviceStatus.DISCONNECTED

    async def next_frame(self, timeout: float | None = None) -> VideoFrame:
        if timeout is None:
            return await self.frames.get()
        return await asyncio.wait_for(self.frames.get(), timeout=timeout)

    def device_health(self) -> tuple[CameraHealth, ...]:
        now = time.monotonic_ns()
        timeout_ns = int(self.device_timeout_s * 1_000_000_000)
        health: list[CameraHealth] = []
        for record in self.devices.values():
            if record.last_seen_ns and now - record.last_seen_ns > timeout_ns:
                status = DeviceStatus.DISCONNECTED
            else:
                status = record.status
            health.append(CameraHealth(
                camera_id=record.device_id,
                status=status,
                fps=record.reported_fps,
                dropped_frames=record.dropped_frames,
                detail=record.detail,
            ))
        return tuple(sorted(health, key=lambda item: item.camera_id))

    def handle_telemetry(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            message = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _LOG.warning("Ignored malformed telemetry datagram from %s", addr)
            return
        if not isinstance(message, dict):
            return
        device_id = message.get("device_id")
        if not isinstance(device_id, str) or not device_id.strip() or len(device_id) > 128:
            return
        record = self.devices.setdefault(device_id, DeviceRecord(device_id=device_id))
        record.last_seen_ns = time.monotonic_ns()
        state = message.get("state", "connected")
        if state in ("streaming", "connected"):
            record.status = DeviceStatus.STREAMING
        elif state in ("disconnected", "stopped"):
            record.status = DeviceStatus.DISCONNECTED
        else:
            record.status = DeviceStatus.DEGRADED
        fps = message.get("fps", 0.0)
        if isinstance(fps, (int, float)) and not isinstance(fps, bool) and 0 <= fps < 1000:
            record.reported_fps = float(fps)
        record.detail = f"telemetry from {addr[0]}"
        record.telemetry = message

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer = writer.get_extra_info("peername")
        device_id = "unknown"
        self._writers.add(writer)
        try:
            while not self._closed:
                prefix = await reader.readexactly(_PREFIX.size)
                magic, header_length = _PREFIX.unpack(prefix)
                if magic != _MAGIC:
                    raise ValueError("Invalid frame magic; expected VTRF")
                if not 1 <= header_length <= _MAX_HEADER_BYTES:
                    raise ValueError(f"Invalid header length: {header_length}")
                header_bytes = await reader.readexactly(header_length)
                header = json.loads(header_bytes.decode("utf-8"))
                if not isinstance(header, dict):
                    raise ValueError("Frame header must be a JSON object")
                candidate_id = header.get("device_id")
                if isinstance(candidate_id, str) and candidate_id.strip():
                    device_id = candidate_id
                device_id, frame = await self._parse_frame_header(header, reader)
                self._accept_frame(device_id, frame)
        except asyncio.IncompleteReadError:
            _LOG.info("Android camera connection closed: %s (%s)", device_id, peer)
        except ValueError as exc:
            _LOG.warning("Rejected Android stream from %s: %s", peer, exc)
            if device_id != "unknown":
                error_record = self.devices.setdefault(
                    device_id, DeviceRecord(device_id=device_id)
                )
                error_record.status = DeviceStatus.ERROR
                error_record.detail = str(exc)
        except (ConnectionError, OSError) as exc:
            _LOG.info("Android stream disconnected from %s: %s", peer, exc)
        finally:
            self._writers.discard(writer)
            closed_record = self.devices.get(device_id)
            if closed_record is not None and closed_record.status is not DeviceStatus.ERROR:
                closed_record.status = DeviceStatus.DISCONNECTED
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _parse_frame_header(
        self, header: dict[str, Any], reader: asyncio.StreamReader
    ) -> tuple[str, VideoFrame]:
        device_id = header.get("device_id")
        timestamp_ns = header.get("timestamp_ns")
        width, height = header.get("width"), header.get("height")
        encoding = header.get("encoding")
        payload_size = header.get("payload_size")
        if not isinstance(device_id, str) or not device_id.strip() or len(device_id) > 128:
            raise ValueError("Header requires a non-empty device_id (max 128 characters)")
        if not isinstance(timestamp_ns, int) or isinstance(timestamp_ns, bool) or timestamp_ns < 0:
            raise ValueError("Header requires a non-negative integer timestamp_ns")
        if not isinstance(width, int) or isinstance(width, bool) or not 1 <= width <= 16384:
            raise ValueError("Frame width is outside the supported range")
        if not isinstance(height, int) or isinstance(height, bool) or not 1 <= height <= 16384:
            raise ValueError("Frame height is outside the supported range")
        if encoding not in ("jpeg", "jpg", "png", "webp", "raw"):
            raise ValueError("Unsupported frame encoding")
        if (
            not isinstance(payload_size, int)
            or isinstance(payload_size, bool)
            or not 1 <= payload_size <= self.max_frame_bytes
        ):
            raise ValueError("Frame payload_size is invalid or exceeds configured maximum")
        payload = await reader.readexactly(payload_size)
        frame = VideoFrame(
            camera_id=device_id, timestamp_ns=timestamp_ns,
            width=width, height=height,
            payload={"encoding": encoding, "data": payload},
        )
        return device_id, frame

    def _accept_frame(self, device_id: str, frame: VideoFrame) -> None:
        record = self.devices.setdefault(device_id, DeviceRecord(device_id=device_id))
        record.status = DeviceStatus.STREAMING
        record.last_seen_ns = time.monotonic_ns()
        record.last_frame_ns = record.last_seen_ns
        record.frames_received += 1
        payload = frame.payload
        if isinstance(payload, dict) and isinstance(payload.get("data"), bytes):
            record.bytes_received += len(payload["data"])
        record.detail = "receiving video frames"
        if self.frames.full():
            try:
                dropped = self.frames.get_nowait()
                dropped_record = self.devices.get(dropped.camera_id)
                if dropped_record is not None:
                    dropped_record.dropped_frames += 1
            except asyncio.QueueEmpty:
                pass
        self.frames.put_nowait(frame)
