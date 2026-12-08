from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from vectra.calibration.models import CameraExtrinsics, CameraIntrinsics
from vectra.cameras.synchronization import SynchronizedFrameSet
from vectra.core.models import CalibrationStatus, Keypoint3D, Pose3D
from vectra.tracking.pose_detection import DetectedPerson
from vectra.tracking.triangulation import (
    ImageKeypointObservation,
    TriangulationError,
    triangulate_keypoint,
)


class PoseFusionError(RuntimeError):
    """Raised when synchronized camera observations cannot form a usable 3D pose."""


class PoseFusionEngine:
    """Fuse selected 2D people into a calibrated 3D pose using triangulation."""

    def __init__(
        self,
        intrinsics: Mapping[str, CameraIntrinsics],
        extrinsics: Mapping[str, CameraExtrinsics],
        *,
        minimum_joint_count: int = 4,
        minimum_confidence: float = 0.25,
        maximum_reprojection_error_px: float = 8.0,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
    ) -> None:
        if minimum_joint_count < 1:
            raise ValueError("minimum_joint_count must be at least 1.")
        if maximum_reprojection_error_px <= 0:
            raise ValueError("maximum_reprojection_error_px must be positive.")
        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1.")
        self._intrinsics = dict(intrinsics)
        self._extrinsics = dict(extrinsics)
        self._minimum_joint_count = minimum_joint_count
        self._minimum_confidence = minimum_confidence
        self._maximum_reprojection_error_px = maximum_reprojection_error_px
        self._cv2 = cv2_module
        self._numpy = numpy_module

    def fuse(
        self,
        synchronized_frames: SynchronizedFrameSet,
        selected_people: Mapping[str, DetectedPerson],
    ) -> Pose3D:
        if not synchronized_frames.synchronized:
            raise PoseFusionError("Cannot fuse camera observations that are not synchronized.")
        if len(selected_people) < 2:
            raise PoseFusionError("At least two selected camera observations are required.")
        frame_cameras = {frame.camera_id for frame in synchronized_frames.frames}
        if not set(selected_people).issubset(frame_cameras):
            raise PoseFusionError("Selected people must belong to the synchronized frame set.")

        calibrated_cameras = set(self._intrinsics) & set(self._extrinsics)
        if not set(selected_people).issubset(calibrated_cameras):
            raise PoseFusionError(
                "Every selected camera must have valid intrinsics and extrinsics."
            )

        observations_by_joint: dict[str, list[ImageKeypointObservation]] = {}
        for camera_id, person in selected_people.items():
            for keypoint in person.keypoints:
                observations_by_joint.setdefault(keypoint.name, []).append(
                    ImageKeypointObservation(
                        camera_id=camera_id,
                        name=keypoint.name,
                        x=keypoint.position.x,
                        y=keypoint.position.y,
                        confidence=keypoint.confidence,
                    )
                )

        fused_keypoints: list[Keypoint3D] = []
        joint_qualities: list[float] = []
        for _joint_name, observations in observations_by_joint.items():
            if len(observations) < 2:
                continue
            try:
                result = triangulate_keypoint(
                    observations,
                    self._intrinsics,
                    self._extrinsics,
                    minimum_confidence=self._minimum_confidence,
                    maximum_reprojection_error_px=self._maximum_reprojection_error_px,
                    cv2_module=self._cv2,
                    numpy_module=self._numpy,
                )
            except TriangulationError:
                continue
            fused_keypoints.append(result.keypoint)
            reprojection_quality = max(
                0.0,
                1.0 - result.reprojection_error_px / self._maximum_reprojection_error_px,
            )
            joint_qualities.append(result.keypoint.confidence * reprojection_quality)

        if len(fused_keypoints) < self._minimum_joint_count:
            raise PoseFusionError(
                f"Only {len(fused_keypoints)} joints could be fused; "
                f"{self._minimum_joint_count} are required."
            )

        quality = sum(joint_qualities) / len(joint_qualities)
        if quality <= 0.0:
            raise PoseFusionError("Fused pose quality is too low for live output.")
        return Pose3D(
            timestamp_ns=synchronized_frames.timestamp_ns,
            keypoints=tuple(fused_keypoints),
            calibration_status=CalibrationStatus.VALID,
            synchronized=True,
            quality=quality,
            metadata={
                "fusion": "multi-camera-triangulation",
                "camera_count": str(len(selected_people)),
            },
        )
