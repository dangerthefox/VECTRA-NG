from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from threading import Event, RLock, Thread, current_thread
from time import monotonic
from typing import Protocol

from vectra.calibration import (
    CalibrationProfile,
    CameraExtrinsics,
    CameraIntrinsics,
    MarkerObservation,
)
from vectra.cameras.manager import CameraManager
from vectra.cameras.synchronization import FrameSynchronizer, SynchronizedFrameSet
from vectra.core.models import Keypoint3D, Pose3D
from vectra.providers.base import (
    ProviderCapabilities,
    ProviderState,
    ProviderStatus,
    TrackingProvider,
)
from vectra.tracking.headset import (
    HeadsetMarkerConfig,
    HeadsetPose,
    fuse_headset_poses,
)
from vectra.tracking.pose_detection import DetectedPerson
from vectra.tracking.postprocessing import PoseProcessor


class NativeTrackingError(RuntimeError):
    """Raised when the native camera tracking engine cannot start."""


class PoseDetector(Protocol):
    def detect(self, image: object) -> tuple[DetectedPerson, ...]: ...


class PoseFuser(Protocol):
    def fuse(
        self,
        synchronized_frames: SynchronizedFrameSet,
        selected_people: Mapping[str, DetectedPerson],
    ) -> Pose3D: ...


class HeadsetMarkerDetector(Protocol):
    def detect(self, image: object) -> tuple[MarkerObservation, ...]: ...


class HeadsetEstimator(Protocol):
    def estimate(
        self,
        camera_id: str,
        observations: tuple[MarkerObservation, ...],
        intrinsics: CameraIntrinsics,
        extrinsics: CameraExtrinsics,
        config: HeadsetMarkerConfig,
    ) -> HeadsetPose | None: ...


PersonSelector = Callable[
    [str, tuple[DetectedPerson, ...]], DetectedPerson | None
]


class NativeTrackingEngine:
    """Runs synchronized camera capture, 2D pose detection, and 3D fusion."""

    def __init__(
        self,
        camera_manager: CameraManager,
        synchronizer: FrameSynchronizer,
        detector: PoseDetector,
        fusion: PoseFuser,
        *,
        target_fps: float = 30.0,
        person_selector: PersonSelector | None = None,
        camera_ids: tuple[str, ...] | None = None,
        pose_processor: PoseProcessor | None = None,
        calibration_profile: CalibrationProfile | None = None,
        headset_pose_estimator: HeadsetEstimator | None = None,
        headset_aruco_detector: HeadsetMarkerDetector | None = None,
        headset_marker_config: HeadsetMarkerConfig | None = None,
    ) -> None:
        if target_fps <= 0:
            raise ValueError("target_fps must be positive.")
        self._cameras = camera_manager
        self._synchronizer = synchronizer
        self._detector = detector
        self._fusion = fusion
        self._period = 1.0 / target_fps
        if camera_ids is not None and (
            len(camera_ids) < 2 or len(set(camera_ids)) != len(camera_ids)
        ):
            raise ValueError("camera_ids must contain at least two unique camera IDs.")
        self._camera_ids = camera_ids
        self._pose_processor = pose_processor
        self._calibration_profile = calibration_profile
        self._headset_pose_estimator = headset_pose_estimator
        self._headset_aruco_detector = headset_aruco_detector
        self._headset_marker_config = headset_marker_config
        self._person_selector = person_selector
        self._stop_event = Event()
        self._state_lock = RLock()
        self._thread: Thread | None = None
        self._running = False
        self._latest_pose: Pose3D | None = None
        self._last_error = ""

    @property
    def is_running(self) -> bool:
        with self._state_lock:
            return self._running

    @property
    def latest_pose(self) -> Pose3D | None:
        with self._state_lock:
            return self._latest_pose

    @property
    def last_error(self) -> str:
        with self._state_lock:
            return self._last_error

    def start(self) -> None:
        with self._state_lock:
            if self._running:
                return
        prepare_detector = getattr(self._detector, "prepare", None)
        if callable(prepare_detector):
            try:
                prepare_detector()
            except Exception as exc:
                raise NativeTrackingError(
                    f"Could not initialize the pose detector: {exc}"
                ) from exc

        camera_ids = self._camera_ids or self._cameras.camera_ids
        if len(camera_ids) < 2:
            raise NativeTrackingError("Native tracking requires at least two registered cameras.")

        try:
            for camera_id in camera_ids:
                self._cameras.start(camera_id)
        except Exception as exc:
            self._cameras.stop_all()
            raise NativeTrackingError(f"Could not start camera '{camera_id}': {exc}") from exc

        if self._pose_processor is not None:
            reset_processor = getattr(self._pose_processor, "reset", None)
            if callable(reset_processor):
                reset_processor()

        self._stop_event.clear()
        thread = Thread(target=self._run_loop, name="vectra-native-tracking", daemon=True)
        with self._state_lock:
            self._thread = thread
            self._running = True
            self._last_error = ""
        try:
            thread.start()
        except RuntimeError as exc:
            self._cameras.stop_all()
            with self._state_lock:
                self._thread = None
                self._running = False
            raise NativeTrackingError("Could not start the native tracking worker.") from exc

    def stop(self) -> None:
        self._stop_event.set()
        with self._state_lock:
            thread = self._thread
        if thread is not None and thread is not current_thread():
            thread.join(timeout=max(1.0, self._period * 3))
        self._cameras.stop_all()
        with self._state_lock:
            self._running = False
            self._thread = None
            self._latest_pose = None

    def process_once(self) -> Pose3D | None:
        with self._state_lock:
            self._latest_pose = None
            self._last_error = ""
        try:
            frames = (
                self._cameras.read_all()
                if self._camera_ids is None
                else self._cameras.read_all(self._camera_ids)
            )
            synchronized = self._synchronizer.synchronize(frames)
            if not synchronized.synchronized:
                self._set_error(synchronized.reason)
                return None

            selected: dict[str, DetectedPerson] = {}
            for frame in synchronized.frames:
                detections = self._detector.detect(frame.image)
                if len(detections) == 1:
                    selected[frame.camera_id] = detections[0]
                elif len(detections) > 1 and self._person_selector is not None:
                    person = self._person_selector(frame.camera_id, detections)
                    if person is not None:
                        selected[frame.camera_id] = person

            if len(selected) < 2:
                self._set_error(
                    "Could not identify one consistent subject in at least two cameras."
                )
                return None

            pose = self._fusion.fuse(synchronized, selected)
            pose = self._attach_headset_pose(pose, synchronized)
            if self._pose_processor is not None:
                pose = self._pose_processor.process(pose)
            if not pose.is_publishable:
                self._set_error("Fusion returned a pose that failed live-output validation.")
                return None
            with self._state_lock:
                self._latest_pose = pose
            return pose
        except Exception as exc:
            self._set_error(str(exc))
            return None

    def _attach_headset_pose(
        self,
        pose: Pose3D,
        synchronized: SynchronizedFrameSet,
    ) -> Pose3D:
        profile = self._calibration_profile
        estimator = self._headset_pose_estimator
        detector = self._headset_aruco_detector
        config = self._headset_marker_config
        if profile is None or estimator is None or detector is None or config is None:
            return pose

        observations = []
        try:
            for frame in synchronized.frames:
                intrinsics = profile.camera_intrinsics.get(frame.camera_id)
                extrinsics = profile.camera_extrinsics.get(frame.camera_id)
                if intrinsics is None or extrinsics is None:
                    continue
                markers = detector.detect(frame.image)
                headset_pose = estimator.estimate(
                    frame.camera_id,
                    markers,
                    intrinsics,
                    extrinsics,
                    config,
                )
                if headset_pose is not None:
                    observations.append(headset_pose)
        except Exception as exc:
            self._set_error(f"Headset marker tracking: {exc}")
            return pose

        fused_head = fuse_headset_poses(tuple(observations))
        if fused_head is None:
            return pose
        head = Keypoint3D(
            name="head",
            position=fused_head.position,
            confidence=fused_head.confidence,
            source_cameras=tuple(fused_head.camera_id.split("+")),
            orientation_euler_deg=fused_head.orientation_euler_deg,
        )
        keypoints = tuple(point for point in pose.keypoints if point.name != "head") + (
            head,
        )
        return replace(pose, keypoints=keypoints)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            started_at = monotonic()
            self.process_once()
            remaining = self._period - (monotonic() - started_at)
            self._stop_event.wait(max(0.0, remaining))

    def _set_error(self, detail: str) -> None:
        with self._state_lock:
            self._last_error = detail


class NativeTrackingProvider(TrackingProvider):
    """Provider adapter exposing the native engine through the shared contract."""

    def __init__(self, engine: NativeTrackingEngine) -> None:
        self._engine = engine

    @property
    def provider_id(self) -> str:
        return "native"

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            camera_tracking=True,
            body_tracking=True,
            marker_tracking=True,
            multi_camera=True,
            pose_ingestion=True,
            tracker_output=(),
        )

    def start(self) -> None:
        self._engine.start()

    def stop(self) -> None:
        self._engine.stop()

    def status(self) -> ProviderStatus:
        running = self._engine.is_running
        return ProviderStatus(
            state=ProviderState.RUNNING if running else ProviderState.STOPPED,
            installed=True,
            running=running,
            pose_feed_connected=self._engine.latest_pose is not None,
            detail=self._engine.last_error or (
                "Native camera tracking is running."
                if running
                else "Native camera tracking is stopped."
            ),
        )

    def latest_pose(self) -> Pose3D | None:
        return self._engine.latest_pose
