from __future__ import annotations

from typing import Any

import pytest

from vectra.cameras.base import CameraFrame
from vectra.cameras.synchronization import FrameSynchronizer
from vectra.calibration import (
    CalibrationProfile,
    CameraExtrinsics,
    CameraIntrinsics,
    MarkerObservation,
)
from vectra.core.models import (
    CalibrationStatus,
    Keypoint2D,
    Keypoint3D,
    Pose3D,
    Vec2,
    Vec3,
)
from vectra.providers.native import (
    NativeTrackingEngine,
    NativeTrackingError,
    NativeTrackingProvider,
)
from vectra.tracking.headset import HeadsetMarkerConfig, HeadsetPose
from vectra.tracking.pose_detection import DetectedPerson


class FakeCameraManager:
    def __init__(self, camera_ids: tuple[str, ...] = ("cam-a", "cam-b")) -> None:
        self.camera_ids = camera_ids
        self.started: list[str] = []
        self.stopped = False

    def start(self, camera_id: str) -> None:
        self.started.append(camera_id)

    def stop_all(self) -> None:
        self.stopped = True

    def read_all(self) -> dict[str, CameraFrame]:
        return {
            camera_id: CameraFrame(camera_id, 1, 1_000_000 + index, image=camera_id)
            for index, camera_id in enumerate(self.camera_ids)
        }


class FakeDetector:
    def __init__(self, people: tuple[DetectedPerson, ...]) -> None:
        self.people = people

    def detect(self, image: object) -> tuple[DetectedPerson, ...]:
        return self.people


class FakeFusion:
    def fuse(self, synchronized: Any, selected: Any) -> Pose3D:
        return Pose3D(
            timestamp_ns=synchronized.timestamp_ns,
            keypoints=(Keypoint3D("hip", Vec3(0.0, 0.0, 1.0), 0.9),),
            calibration_status=CalibrationStatus.VALID,
            synchronized=True,
            quality=0.9,
        )


def detected_person(person_index: int = 0) -> DetectedPerson:
    return DetectedPerson(
        person_index,
        (Keypoint2D("hip", Vec2(10.0, 20.0), 0.9),),
        0.9,
    )


def engine(
    camera_manager: FakeCameraManager | None = None,
    people: tuple[DetectedPerson, ...] = (detected_person(),),
    selector: Any = None,
) -> NativeTrackingEngine:
    return NativeTrackingEngine(
        camera_manager or FakeCameraManager(),
        FrameSynchronizer(max_skew_ms=20.0),
        FakeDetector(people),
        FakeFusion(),
        person_selector=selector,
    )


def test_native_engine_fuses_a_single_subject_from_two_cameras() -> None:
    native = engine()
    pose = native.process_once()

    assert pose is not None
    assert pose.is_publishable
    assert native.latest_pose == pose
    assert native.last_error == ""


def test_native_engine_does_not_guess_between_multiple_people() -> None:
    native = engine(people=(detected_person(0), detected_person(1)))

    assert native.process_once() is None
    assert "consistent subject" in native.last_error


def test_native_engine_uses_explicit_person_selector() -> None:
    native = engine(
        people=(detected_person(0), detected_person(1)),
        selector=lambda camera_id, people: people[1],
    )

    assert native.process_once() is not None


def test_native_engine_requires_two_registered_cameras() -> None:
    native = engine(camera_manager=FakeCameraManager(("cam-a",)))

    with pytest.raises(NativeTrackingError, match="at least two"):
        native.start()


def test_native_provider_exposes_engine_status_and_pose() -> None:
    native_engine = engine()
    provider = NativeTrackingProvider(native_engine)

    assert provider.provider_id == "native"
    assert provider.status().running is False
    assert provider.latest_pose() is None
    assert provider.capabilities.multi_camera


def test_native_provider_starts_and_stops_worker() -> None:
    provider = NativeTrackingProvider(engine())

    provider.start()
    assert provider.status().running
    provider.stop()

    assert not provider.status().running
    assert provider.latest_pose() is None



class FakeArucoDetector:
    def detect(self, image: object) -> tuple[MarkerObservation, ...]:
        return ()


class FakeHeadsetEstimator:
    def estimate(
        self,
        camera_id: str,
        observations: Any,
        intrinsics: Any,
        extrinsics: Any,
        config: Any,
    ) -> HeadsetPose:
        x = 0.0 if camera_id == "cam-a" else 2.0
        return HeadsetPose(
            camera_id,
            config.marker_id,
            Vec3(x, 1.7, 0.0),
            Vec3(0.0, 10.0, 0.0),
            0.5,
            0.9,
        )


def test_native_engine_fuses_headset_marker_into_body_pose() -> None:
    intrinsics = {
        camera_id: CameraIntrinsics(
            camera_id,
            640,
            480,
            (500.0, 0.0, 320.0, 0.0, 500.0, 240.0, 0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0, 0.0, 0.0),
            0.5,
        )
        for camera_id in ("cam-a", "cam-b")
    }
    extrinsics = {
        camera_id: CameraExtrinsics(
            camera_id,
            (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            0.5,
            (10,),
        )
        for camera_id in ("cam-a", "cam-b")
    }
    profile = CalibrationProfile(
        "room",
        "room-origin",
        intrinsics,
        extrinsics,
        (),
        1,
    )
    native = NativeTrackingEngine(
        FakeCameraManager(),
        FrameSynchronizer(max_skew_ms=20.0),
        FakeDetector((detected_person(),)),
        FakeFusion(),
        calibration_profile=profile,
        headset_pose_estimator=FakeHeadsetEstimator(),
        headset_aruco_detector=FakeArucoDetector(),
        headset_marker_config=HeadsetMarkerConfig(marker_id=7),
    )

    pose = native.process_once()

    assert pose is not None
    head = next(item for item in pose.keypoints if item.name == "head")
    assert head.position == Vec3(1.0, 1.7, 0.0)
    assert head.source_cameras == ("cam-a", "cam-b")
    assert head.orientation_euler_deg == Vec3(0.0, 10.0, 0.0)
