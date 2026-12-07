from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CameraDevice:
    device_id: str
    name: str
    backend: str
    index: int | None = None


@dataclass(frozen=True, slots=True)
class CameraFrame:
    camera_id: str
    sequence: int
    timestamp_ns: int
    image: Any
    rotation_degrees: int = 0


class CameraError(RuntimeError):
    """Base exception for camera discovery and capture failures."""


class CameraUnavailableError(CameraError):
    """Raised when a camera cannot be opened."""


class CameraNotRunningError(CameraError):
    """Raised when a frame is requested from a stopped camera."""


class CameraSource(ABC):
    """Normalized interface implemented by USB, IP, and Android camera sources."""

    @property
    @abstractmethod
    def device(self) -> CameraDevice:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_open(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def open(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def read(self) -> CameraFrame | None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError
