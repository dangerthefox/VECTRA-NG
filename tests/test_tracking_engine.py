from vectra.core.interfaces import VideoFrame
from vectra.core.models import (CalibrationStatus, Keypoint2D, Keypoint3D, Pose3D, Vec2, Vec3)
from vectra.sync.synchronizer import FrameSynchronizer
from vectra.tracking.engine import TrackingEngine
from vectra.vision.contracts import PoseObservation


class Detector:
    def detect(self, frame):
        return (PoseObservation(frame.camera_id, frame.timestamp_ns,
                                (Keypoint2D("hip", Vec2(1, 2), 0.9),)),)


class Reconstructor:
    def reconstruct(self, observations, *, timestamp_ns, skew_ns):
        return Pose3D(timestamp_ns,
                      (Keypoint3D("hip", Vec3(0, 0, 1), 0.9,
                                  tuple(item.camera_id for item in observations)),),
                      CalibrationStatus.VALID, skew_ns <= 10, 0.9)


def test_tracking_engine_runs_detector_and_reconstructor_after_sync():
    engine = TrackingEngine(Detector(), Reconstructor(),
                            FrameSynchronizer(("a", "b"), tolerance_ns=10))
    first = engine.ingest(VideoFrame("a", 100, 640, 480, b"a"))
    assert first.pose is None and not first.synchronized
    second = engine.ingest(VideoFrame("b", 105, 640, 480, b"b"))
    assert second.pose is not None
    assert second.synchronized
    assert second.pose.is_publishable
