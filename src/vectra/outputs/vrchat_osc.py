from __future__ import annotations

import math
import socket
import struct
from collections.abc import Callable
from typing import Protocol

from vectra.core.models import Keypoint3D, Pose3D, Vec3


class OSCTransport(Protocol):
    def sendto(self, data: bytes, address: tuple[str, int]) -> int: ...
    def close(self) -> None: ...


class TrackingSpaceTransform:
    """Map VECTRA room coordinates into VRChat's tracking coordinate frame."""

    def __init__(
        self,
        *,
        origin: Vec3 = Vec3(0.0, 0.0, 0.0),
        yaw_degrees: float = 0.0,
        scale: float = 1.0,
    ) -> None:
        if scale <= 0:
            raise ValueError("Tracking-space scale must be positive.")
        self.origin = origin
        self.yaw_degrees = yaw_degrees
        self.scale = scale

    def position(self, point: Vec3) -> Vec3:
        x = point.x - self.origin.x
        y = point.y - self.origin.y
        z = point.z - self.origin.z
        yaw = math.radians(self.yaw_degrees)
        cosine = math.cos(yaw)
        sine = math.sin(yaw)
        return Vec3(
            (x * cosine + z * sine) * self.scale,
            y * self.scale,
            (-x * sine + z * cosine) * self.scale,
        )

    def orientation(self, euler_degrees: Vec3) -> Vec3:
        return Vec3(
            euler_degrees.x,
            euler_degrees.y + self.yaw_degrees,
            euler_degrees.z,
        )


class VRChatOSCOutput:
    """Send body tracker positions and available rotations to VRChat over OSC."""

    TRACKER_KEYPOINTS = (
        (1, "hip"),
        (2, "chest"),
        (3, "left_ankle"),
        (4, "right_ankle"),
        (5, "left_knee"),
        (6, "right_knee"),
        (7, "left_upper_arm"),
        (8, "right_upper_arm"),
    )

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        *,
        transform: TrackingSpaceTransform | None = None,
        enabled_tracker_ids: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8),
        transport_factory: Callable[[], OSCTransport] | None = None,
    ) -> None:
        if not host:
            raise ValueError("OSC host cannot be empty.")
        if not 1 <= port <= 65535:
            raise ValueError("OSC port must be between 1 and 65535.")
        if not enabled_tracker_ids or any(
            tracker_id not in range(1, 9) for tracker_id in enabled_tracker_ids
        ):
            raise ValueError("Enabled tracker IDs must be selected from 1 through 8.")
        if len(set(enabled_tracker_ids)) != len(enabled_tracker_ids):
            raise ValueError("Enabled tracker IDs must be unique.")
        self.host = host
        self.port = port
        self.transform = transform or TrackingSpaceTransform()
        self.enabled_tracker_ids = frozenset(enabled_tracker_ids)
        self._transport = (
            transport_factory()
            if transport_factory is not None
            else socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        )

    def publish(self, pose: Pose3D) -> None:
        points = {keypoint.name: keypoint for keypoint in pose.keypoints}
        positions = tuple(
            item
            for item in self._tracker_positions(points)
            if item[0] in self.enabled_tracker_ids
        )
        head = points.get("head")
        if not positions and head is None:
            raise ValueError("Pose does not contain enough recognized body joints.")

        destination = (self.host, self.port)
        for tracker_id, position, orientation in positions:
            address = f"/tracking/trackers/{tracker_id}/position"
            self._send_vector(address, position, destination)
            if orientation is not None:
                rotation_address = f"/tracking/trackers/{tracker_id}/rotation"
                self._send_vector(rotation_address, orientation, destination)

        if head is not None:
            self._send_vector(
                "/tracking/trackers/head/position",
                head.position,
                destination,
            )
            if head.orientation_euler_deg is not None:
                self._send_vector(
                    "/tracking/trackers/head/rotation",
                    head.orientation_euler_deg,
                    destination,
                )

    def close(self) -> None:
        self._transport.close()

    def _send_vector(
        self, address: str, vector: Vec3, destination: tuple[str, int]
    ) -> None:
        self._transport.sendto(
            encode_osc_vector3(address, self._transform_vector(address, vector)),
            destination,
        )

    def _transform_vector(self, address: str, vector: Vec3) -> Vec3:
        if address.endswith("/rotation"):
            return self.transform.orientation(vector)
        return self.transform.position(vector)

    def _tracker_positions(
        self, points: dict[str, Keypoint3D]
    ) -> tuple[tuple[int, Vec3, Vec3 | None], ...]:
        result: list[tuple[int, Vec3, Vec3 | None]] = []
        for tracker_id, keypoint_name in self.TRACKER_KEYPOINTS:
            keypoint = points.get(keypoint_name)
            if keypoint is not None:
                result.append(
                    (tracker_id, keypoint.position, keypoint.orientation_euler_deg)
                )

        hip = self._midpoint(points, "left_hip", "right_hip")
        if hip is not None and "hip" not in points:
            result.append((1, hip, None))
        chest = self._midpoint(points, "left_shoulder", "right_shoulder")
        if chest is not None and "chest" not in points:
            result.append((2, chest, None))
        left_upper_arm = self._midpoint(points, "left_shoulder", "left_elbow")
        if left_upper_arm is not None and "left_upper_arm" not in points:
            result.append((7, left_upper_arm, None))
        right_upper_arm = self._midpoint(points, "right_shoulder", "right_elbow")
        if right_upper_arm is not None and "right_upper_arm" not in points:
            result.append((8, right_upper_arm, None))
        return tuple(sorted(result, key=lambda item: item[0]))

    @staticmethod
    def _midpoint(
        points: dict[str, Keypoint3D], left_name: str, right_name: str
    ) -> Vec3 | None:
        left = points.get(left_name)
        right = points.get(right_name)
        if left is None or right is None:
            return None
        return Vec3(
            (left.position.x + right.position.x) / 2,
            (left.position.y + right.position.y) / 2,
            (left.position.z + right.position.z) / 2,
        )


def _osc_string(value: str) -> bytes:
    encoded = value.encode("utf-8") + b"\0"
    return encoded + b"\0" * ((-len(encoded)) % 4)


def encode_osc_vector3(address: str, vector: Vec3) -> bytes:
    """Encode one OSC message carrying a three-float vector."""
    if not address.startswith("/"):
        raise ValueError("OSC addresses must begin with '/'.")
    values = (vector.x, vector.y, vector.z)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("OSC vector values must be finite.")
    return (
        _osc_string(address)
        + _osc_string(",fff")
        + struct.pack(">fff", *values)
    )
