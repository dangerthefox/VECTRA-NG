from __future__ import annotations

from dataclasses import dataclass

from vectra.core.output_gate import LiveOutputGate
from vectra.devices.registry import DeviceRegistry
from vectra.tracking.engine import TrackingEngine, TrackingResult


@dataclass(frozen=True, slots=True)
class SessionStatus:
    running: bool
    connected_cameras: int
    last_result: TrackingResult | None
    output_enabled: bool


class CameraTrackingSession:
    """Application-level coordinator for camera capture and tracking.

    This service is the backend boundary used by the desktop UI: widgets issue
    start/stop/tick commands and observe immutable status, while device and
    tracking subsystems remain independent of the presentation layer.
    """

    def __init__(self, devices: DeviceRegistry, engine: TrackingEngine,
                 output: object | None = None) -> None:
        self.devices = devices
        self.engine = engine
        self.output = output
        self.output_gate = LiveOutputGate()
        self._running = False
        self._last_result: TrackingResult | None = None

    def start(self) -> dict[str, str | None]:
        outcomes = self.devices.connect_all()
        failures = {camera_id: error for camera_id, error in outcomes.items()
                    if error is not None}
        if failures:
            self.devices.close_all()
            self._running = False
            details = "; ".join(f"{camera_id}: {error}"
                                 for camera_id, error in failures.items())
            raise RuntimeError(f"Could not start camera session: {details}")
        self._running = True
        return outcomes

    def tick(self) -> TrackingResult | None:
        if not self._running:
            raise RuntimeError("Tracking session is not running.")
        result: TrackingResult | None = None
        for source in self.devices.sources():
            frame = source.read()
            if frame is not None:
                result = self.engine.ingest(frame)
        if result is not None:
            self._last_result = result
            if self.output is not None and result.pose is not None:
                self.output_gate.publish(result.pose, self.output)
        return result

    def stop(self) -> None:
        self._running = False
        self.devices.close_all()

    def status(self) -> SessionStatus:
        connected = sum(1 for item in self.devices.snapshot()
                        if item.status.value == "streaming")
        return SessionStatus(self._running, connected, self._last_result,
                             self.output is not None)
