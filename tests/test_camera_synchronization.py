from __future__ import annotations

from vectra.cameras.base import CameraFrame
from vectra.cameras.synchronization import FrameSynchronizer


def frame(camera_id: str, timestamp_ns: int) -> CameraFrame:
    return CameraFrame(camera_id, 1, timestamp_ns, image=None)


def test_synchronizer_accepts_frames_within_skew_limit() -> None:
    result = FrameSynchronizer(max_skew_ms=15).synchronize(
        {"left": frame("left", 1_000_000), "right": frame("right", 8_000_000)}
    )

    assert result.synchronized
    assert result.skew_ns == 7_000_000
    assert result.timestamp_ns == 4_500_000


def test_synchronizer_rejects_excessive_skew() -> None:
    result = FrameSynchronizer(max_skew_ms=10).synchronize(
        {"left": frame("left", 1_000_000), "right": frame("right", 20_000_000)}
    )

    assert not result.synchronized
    assert "exceeds" in result.reason


def test_synchronizer_requires_two_camera_observations() -> None:
    result = FrameSynchronizer().synchronize({"left": frame("left", 1_000_000)})

    assert not result.synchronized
    assert "at least 2" in result.reason


def test_synchronizer_rejects_mismatched_camera_ids() -> None:
    result = FrameSynchronizer().synchronize(
        {"left": frame("right", 1_000_000), "other": frame("other", 2_000_000)}
    )

    assert not result.synchronized
    assert "IDs do not match" in result.reason
