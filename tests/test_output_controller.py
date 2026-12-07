from __future__ import annotations

from vectra.core.models import CalibrationStatus, Keypoint3D, Pose3D, Vec3
from vectra.core.output_gate import LiveOutputGate
from vectra.outputs.controller import LiveOutputController, OutputControllerError
from vectra.providers.base import ProviderState, ProviderStatus


class FakeProvider:
    def __init__(self, pose: Pose3D | None, running: bool = True) -> None:
        self.pose = pose
        self.running = running

    def latest_pose(self) -> Pose3D | None:
        return self.pose

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            state=ProviderState.RUNNING if self.running else ProviderState.STOPPED,
            installed=True,
            running=self.running,
        )


class FakeOutput:
    def __init__(self) -> None:
        self.received: list[Pose3D] = []

    def publish(self, pose: Pose3D) -> None:
        self.received.append(pose)


def valid_pose(timestamp_ns: int = 100) -> Pose3D:
    return Pose3D(
        timestamp_ns=timestamp_ns,
        keypoints=(Keypoint3D("hip", Vec3(0.0, 1.0, 0.0), 0.9),),
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.9,
    )


def test_live_output_controller_publishes_each_pose_once() -> None:
    output = FakeOutput()
    controller = LiveOutputController(FakeProvider(valid_pose()), output)

    assert controller.publish_once(now_ns=100)
    assert not controller.publish_once(now_ns=100)
    assert output.received == [valid_pose()]


def test_live_output_controller_rejects_stale_pose() -> None:
    controller = LiveOutputController(
        FakeProvider(valid_pose(1)),
        FakeOutput(),
        gate=LiveOutputGate(max_pose_age_ms=100),
    )

    assert not controller.publish_once(now_ns=1_000_000_000)
    assert "stale" in controller.last_error


def test_live_output_controller_requires_running_provider() -> None:
    controller = LiveOutputController(
        FakeProvider(valid_pose(), running=False),
        FakeOutput(),
    )

    try:
        controller.start()
    except OutputControllerError as exc:
        assert "must be running" in str(exc)
    else:
        raise AssertionError("Expected output start to be rejected.")
