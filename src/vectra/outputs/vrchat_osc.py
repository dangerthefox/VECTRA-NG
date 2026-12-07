from __future__ import annotations

import socket
import struct
from collections.abc import Callable
from typing import Protocol

from vectra.core.models import Keypoint3D, Pose3D, Vec3


class OSCTransport(Protocol):
    def sendto(self, data: bytes, address: tuple[str, int]) -> int: ...
    def close(self) -> None: ...


class VRChatOSCOutput:
    """Send normalized body tracker positions to VRChat's OSC tracker endpoints."""

    TRACKER_KEYPOINTS = (
        (1, "hip"),
        (2, "chest"),
        (3, "left_ankle"),
        (4, "right_ankle"),
        (5, "left_knee"),
        (6, "right_knee"),
        (7, "left_elbow"),
        (8, "right_elbow"),
    )

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9000,
        *,
        transport_factory: Callable[[], OSCTransport] | None = None,
    ) -> None:
        if not host:
            raise ValueError("OSC host cannot be empty.")
        if not 1 <= port <= 65535:
            raise ValueError("OSC port must be between 1 and 65535.")
        self.host = host
        self.port = port
        self._transport = (
            transport_factory()
            if transport_factory is not None
            else socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        )

    def publish(self, pose: Pose3D) -> None:
        points = {keypoint.name: keypoint for keypoint in pose.keypoints}
        positions = self._tracker_positions(points)
        if not positions:
            raise ValueError("Pose does not contain enough recognized body joints.")

        destination = (self.host, self.port)
        for tracker_id, position, orientation in positions:
            address = f"/tracking/trackers/{tracker_id}/position"
            self._transport.sendto(
                encode_osc_vector3(address, position),
                destination,
            )
            if orientation is not None:
                rotation_address = f"/tracking/trackers/{tracker_id}/rotation"
                self._transport.sendto(
                    encode_osc_vector3(rotation_address, orientation),
                    destination,
                )

    def close(self) -> None:
        self._transport.close()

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
    return (
        _osc_string(address)
        + _osc_string(",fff")
        + struct.pack(">fff", vector.x, vector.y, vector.z)
    )
