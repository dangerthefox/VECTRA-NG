from __future__ import annotations

from pathlib import Path
from typing import Protocol

from vectra.core.models import Pose3D
from vectra.providers.base import (
    ProviderCapabilities,
    ProviderState,
    ProviderStatus,
    ProviderUnavailableError,
    TrackingProvider,
)
from vectra.providers.driver4vr.discovery import Driver4VRDiscovery
from vectra.providers.driver4vr.process import SystemProcessController


class ProcessController(Protocol):
    def is_running(self, executable: Path | None) -> bool: ...
    def launch(self, executable: Path) -> None: ...
    def stop_owned(self) -> None: ...


class Driver4VRAdapter(TrackingProvider):
    """Lifecycle adapter for Driver4VR.

    This first milestone detects and manages the external application. It does
    not claim to ingest Driver4VR pose data: a documented data transport/API
    must be verified before pose_feed_connected can become true.
    """

    def __init__(
        self,
        executable_path: str | Path | None = None,
        *,
        auto_launch: bool = False,
        discovery: Driver4VRDiscovery | None = None,
        process_controller: ProcessController | None = None,
    ) -> None:
        self._discovery = discovery or Driver4VRDiscovery(executable_path)
        self._process = process_controller or SystemProcessController()
        self._auto_launch = auto_launch
        self._executable: Path | None = None

    @property
    def provider_id(self) -> str:
        return "driver4vr"

    @property
    def capabilities(self) -> ProviderCapabilities:
        # These are product-level capabilities, not a promise that VECTRA can
        # receive their data through a supported integration interface.
        return ProviderCapabilities(
            camera_tracking=True,
            body_tracking=True,
            marker_tracking=True,
            multi_camera=False,
            pose_ingestion=False,
            tracker_output=("steamvr", "vrchat"),
        )

    def start(self) -> None:
        self._executable = self._discovery.find_executable()
        if self._process.is_running(self._executable):
            return
        if self._executable is None:
            raise ProviderUnavailableError(
                "Driver4VR was not found. Install it or configure its executable path."
            )
        if not self._auto_launch:
            raise ProviderUnavailableError(
                "Driver4VR is installed but not running. Start it manually or enable "
                "auto_launch in VECTRA settings."
            )
        self._process.launch(self._executable)
        if not self._process.is_running(self._executable):
            raise ProviderUnavailableError("Driver4VR launch was requested but it is not running.")

    def stop(self) -> None:
        # Never terminate a Driver4VR instance that VECTRA did not launch.
        self._process.stop_owned()

    def status(self) -> ProviderStatus:
        self._executable = self._discovery.find_executable()
        installed = self._executable is not None
        running = self._process.is_running(self._executable)
        if running:
            state = ProviderState.RUNNING
            detail = "Driver4VR is running; VECTRA pose-data transport is not connected."
        elif installed:
            state = ProviderState.STOPPED
            detail = "Driver4VR is installed but not running."
        else:
            state = ProviderState.UNAVAILABLE
            detail = "Driver4VR executable was not found."
        return ProviderStatus(
            state=state,
            installed=installed,
            running=running,
            pose_feed_connected=False,
            detail=detail,
        )

    def latest_pose(self) -> Pose3D | None:
        # Deliberately unavailable until a supported bridge is implemented.
        return None
