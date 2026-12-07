from vectra.core.models import Pose3D


class OutputLockedError(RuntimeError):
    """Raised when a pose is not safe to publish to a live tracking adapter."""


class LiveOutputGate:
    """Blocks stale, unsynchronized, or uncalibrated poses at the adapter boundary."""

    def publish(self, pose: Pose3D, output: object) -> None:
        if not pose.is_publishable:
            raise OutputLockedError(
                "Live output is locked: fresh synchronized pose data and valid room "
                "calibration are required."
            )
        publish = getattr(output, "publish", None)
        if not callable(publish):
            raise TypeError("Output adapter must implement publish(pose).")
        publish(pose)
