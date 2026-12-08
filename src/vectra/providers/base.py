from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

from vectra.core.models import Pose3D


class ProviderState(StrEnum):
    UNAVAILABLE = "unavailable"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    DEGRADED = "degraded"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    """Capabilities advertised by a tracking provider."""

    camera_tracking: bool = False
    body_tracking: bool = False
    marker_tracking: bool = False
    multi_camera: bool = False
    pose_ingestion: bool = False
    tracker_output: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    state: ProviderState
    installed: bool
    running: bool
    pose_feed_connected: bool = False
    detail: str = ""


class ProviderError(RuntimeError):
    """Base exception for provider lifecycle and integration failures."""


class ProviderUnavailableError(ProviderError):
    """Raised when a provider cannot be started or selected."""


class TrackingProvider(ABC):
    """Common lifecycle and pose contract for native and external engines."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        raise NotImplementedError

    @property
    @abstractmethod
    def capabilities(self) -> ProviderCapabilities:
        raise NotImplementedError

    @abstractmethod
    def start(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def status(self) -> ProviderStatus:
        raise NotImplementedError

    @abstractmethod
    def latest_pose(self) -> Pose3D | None:
        """Return the newest normalized pose, or None when no feed is available."""
        raise NotImplementedError
