"""Native tracking and multi-camera reconstruction."""

from vectra.tracking.fusion import PoseFusionEngine, PoseFusionError
from vectra.tracking.headset import (
    HeadsetMarkerConfig,
    HeadsetPose,
    HeadsetPoseEstimator,
    fuse_headset_poses,
)
from vectra.tracking.pose_detection import (
    DetectedPerson,
    PoseModelUnavailableError,
    YoloPoseDetector,
)
from vectra.tracking.triangulation import (
    ImageKeypointObservation,
    TriangulatedKeypoint,
    TriangulationError,
    triangulate_keypoint,
)

__all__ = [
    "PoseFusionEngine",
    "PoseFusionError",
    "CompositePoseProcessor",
    "HeadsetMarkerConfig",
    "HeadsetPose",
    "HeadsetPoseEstimator",
    "DetectedPerson",
    "PoseModelUnavailableError",
    "PoseSmoother",
    "YoloPoseDetector",
    "fuse_headset_poses",
    "ImageKeypointObservation",
    "TriangulatedKeypoint",
    "SkeletonSolver",
    "TriangulationError",
    "triangulate_keypoint",
]
