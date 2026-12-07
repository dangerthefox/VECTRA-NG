"""Camera acquisition contracts and source implementations."""

from vectra.cameras.android import AndroidCameraHub, NetworkCameraSource
from vectra.cameras.base import (
    CameraDevice,
    CameraError,
    CameraFrame,
    CameraNotRunningError,
    CameraSource,
    CameraUnavailableError,
)
from vectra.cameras.manager import CameraManager
from vectra.cameras.opencv import OpenCVCameraSource, discover_local_cameras
from vectra.cameras.synchronization import FrameSynchronizer, SynchronizedFrameSet

__all__ = [
    "AndroidCameraHub",
    "NetworkCameraSource",
    "CameraDevice",
    "CameraError",
    "CameraFrame",
    "CameraManager",
    "CameraNotRunningError",
    "CameraSource",
    "CameraUnavailableError",
    "FrameSynchronizer",
    "OpenCVCameraSource",
    "SynchronizedFrameSet",
    "discover_local_cameras",
]
