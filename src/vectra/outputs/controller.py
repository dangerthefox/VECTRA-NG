from __future__ import annotations

from threading import Event, RLock, Thread, current_thread
from time import monotonic
from typing import Protocol

from vectra.core.models import Pose3D
from vectra.core.output_gate import LiveOutputGate, OutputLockedError
from vectra.providers.base import ProviderStatus


class PoseProvider(Protocol):
    def latest_pose(self) -> Pose3D | None: ...

    def status(self) -> ProviderStatus: ...


class PoseOutput(Protocol):
    def publish(self, pose: Pose3D) -> None: ...


class OutputControllerError(RuntimeError):
    """Raised when live output cannot be started or maintained."""


class LiveOutputController:
    """Publishes each fresh provider pose once, always through LiveOutputGate."""

    def __init__(
        self,
        provider: PoseProvider,
        output: PoseOutput,
        *,
        gate: LiveOutputGate | None = None,
        target_fps: float = 30.0,
    ) -> None:
        if target_fps <= 0:
            raise ValueError("target_fps must be positive.")
        self._provider = provider
        self._output = output
        self._gate = gate or LiveOutputGate()
        self._period = 1.0 / target_fps
        self._stop_event = Event()
        self._lock = RLock()
        self._thread: Thread | None = None
        self._running = False
        self._last_timestamp_ns: int | None = None
        self._last_error = ""

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
        status = self._provider.status()
        if not status.running:
            raise OutputControllerError("Tracking provider must be running before output starts.")
        self._stop_event.clear()
        thread = Thread(target=self._run_loop, name="vectra-live-output", daemon=True)
        with self._lock:
            self._thread = thread
            self._running = True
            self._last_error = ""
        try:
            thread.start()
        except RuntimeError as exc:
            with self._lock:
                self._thread = None
                self._running = False
            raise OutputControllerError("Could not start the live-output worker.") from exc

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not current_thread():
            thread.join(timeout=max(1.0, self._period * 3))
        with self._lock:
            self._thread = None
            self._running = False

    def publish_once(self, *, now_ns: int | None = None) -> bool:
        pose = self._provider.latest_pose()
        if pose is None:
            self._set_error("No fused 3D pose is available.")
            return False
        with self._lock:
            if pose.timestamp_ns == self._last_timestamp_ns:
                return False
        try:
            self._gate.publish(pose, self._output, now_ns=now_ns)
        except (OutputLockedError, OSError, ValueError) as exc:
            self._set_error(str(exc))
            return False
        with self._lock:
            self._last_timestamp_ns = pose.timestamp_ns
            self._last_error = ""
        return True

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            started_at = monotonic()
            self.publish_once()
            remaining = self._period - (monotonic() - started_at)
            self._stop_event.wait(max(0.0, remaining))

    def _set_error(self, detail: str) -> None:
        with self._lock:
            self._last_error = detail
