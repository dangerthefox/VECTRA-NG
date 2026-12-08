import pytest

from vectra.core.models import (
    CalibrationStatus,
    Keypoint3D,
    Pose3D,
    Vec3,
)
from vectra.core.output_gate import LiveOutputGate, OutputLockedError


class FakeOutput:
    def __init__(self):
        self.received = []

    def publish(self, pose):
        self.received.append(pose)


def test_uncalibrated_pose_is_blocked():
    pose = Pose3D(
        timestamp_ns=1,
        keypoints=(),
        calibration_status=CalibrationStatus.ROOM_UNCALIBRATED,
        synchronized=False,
        quality=0.0,
    )
    with pytest.raises(OutputLockedError):
        LiveOutputGate().publish(pose, FakeOutput())


def test_valid_pose_reaches_adapter():
    pose = Pose3D(
        timestamp_ns=10,
        keypoints=(Keypoint3D("hip", Vec3(0, 0, 0), 0.95, ("cam-a", "cam-b")),),
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.95,
    )
    output = FakeOutput()
    LiveOutputGate().publish(pose, output, now_ns=10)
    assert output.received == [pose]


def test_stale_pose_is_blocked() -> None:
    pose = Pose3D(
        timestamp_ns=1,
        keypoints=(Keypoint3D("hip", Vec3(0, 0, 0), 0.95),),
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.95,
    )
    with pytest.raises(OutputLockedError, match="stale"):
        LiveOutputGate(max_pose_age_ms=100).publish(pose, FakeOutput(), now_ns=1_000_000_000)


def test_future_pose_timestamp_is_blocked() -> None:
    pose = Pose3D(
        timestamp_ns=1_000_000_000,
        keypoints=(Keypoint3D("hip", Vec3(0, 0, 0), 0.95),),
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.95,
    )
    with pytest.raises(OutputLockedError, match="future"):
        LiveOutputGate().publish(pose, FakeOutput(), now_ns=1)


def test_invalid_pose_timestamp_is_blocked() -> None:
    pose = Pose3D(
        timestamp_ns=0,
        keypoints=(Keypoint3D("hip", Vec3(0, 0, 0), 0.95),),
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.95,
    )
    with pytest.raises(OutputLockedError, match="timestamp is invalid"):
        LiveOutputGate().publish(pose, FakeOutput(), now_ns=0)
