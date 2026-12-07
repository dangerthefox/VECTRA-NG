from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from vectra.core.models import CameraHealth


@dataclass(frozen=True, slots=True)
class VideoFrame:
    camera_id: str
    timestamp_ns: int
    width: int
    height: int
    payload: object


class CameraSource(ABC):
    @abstractmethod
    def open(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def read(self) -> VideoFrame | None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def health(self) -> CameraHealth:
        raise NotImplementedError
