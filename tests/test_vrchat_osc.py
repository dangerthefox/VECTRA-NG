from __future__ import annotations

import struct

import pytest

from vectra.core.models import (
    CalibrationStatus,
    Keypoint3D,
    Pose3D,
    Vec3,
)
from vectra.core.output_gate import LiveOutputGate
from vectra.outputs.vrchat_osc import (
    TrackingSpaceTransform,
    VRChatOSCOutput,
    encode_osc_vector3,
)


class FakeTransport:
    def __init__(self) -> None:
        self.messages: list[tuple[bytes, tuple[str, int]]] = []
        self.closed = False

    def sendto(self, data: bytes, address: tuple[str, int]) -> int:
        self.messages.append((data, address))
        return len(data)

    def close(self) -> None:
        self.closed = True


def valid_pose(keypoints: tuple[Keypoint3D, ...]) -> Pose3D:
    return Pose3D(
        timestamp_ns=100,
        keypoints=keypoints,
        calibration_status=CalibrationStatus.VALID,
        synchronized=True,
        quality=0.9,
    )


def read_osc_string(packet: bytes, offset: int = 0) -> tuple[str, int]:
    end = packet.index(b"\0", offset)
    value = packet[offset:end].decode("utf-8")
    return value, (end + 4) & ~3


def test_osc_vector3_packet_encodes_address_type_and_floats() -> None:
    packet = encode_osc_vector3("/tracking/test/position", Vec3(1.0, 2.0, 3.0))
    address, offset = read_osc_string(packet)
    tags, offset = read_osc_string(packet, offset)

    assert address == "/tracking/test/position"
    assert tags == ",fff"
    assert struct.unpack(">fff", packet[offset:]) == (1.0, 2.0, 3.0)


def test_vrchat_output_sends_mapped_tracker_positions_through_gate() -> None:
    transport = FakeTransport()
    output = VRChatOSCOutput(
        transport_factory=lambda: transport,
    )
    points = (
        Keypoint3D("left_hip", Vec3(-0.1, 1.0, 0.0), 0.9),
        Keypoint3D("right_hip", Vec3(0.1, 1.0, 0.0), 0.9),
        Keypoint3D("left_shoulder", Vec3(-0.2, 1.4, 0.0), 0.9),
        Keypoint3D("right_shoulder", Vec3(0.2, 1.4, 0.0), 0.9),
        Keypoint3D("left_ankle", Vec3(-0.1, 0.0, 0.0), 0.9),
        Keypoint3D("right_ankle", Vec3(0.1, 0.0, 0.0), 0.9),
        Keypoint3D("left_knee", Vec3(-0.1, 0.5, 0.0), 0.9),
        Keypoint3D("right_knee", Vec3(0.1, 0.5, 0.0), 0.9),
        Keypoint3D("left_elbow", Vec3(-0.4, 1.2, 0.0), 0.9),
        Keypoint3D("right_elbow", Vec3(0.4, 1.2, 0.0), 0.9),
    )
    pose = valid_pose(points)

    LiveOutputGate().publish(pose, output, now_ns=100)

    assert len(transport.messages) == 8
    addresses = [read_osc_string(message)[0] for message, _ in transport.messages]
    assert "/tracking/trackers/1/position" in addresses
    assert "/tracking/trackers/8/position" in addresses
    assert all(destination == ("127.0.0.1", 9000) for _, destination in transport.messages)


def test_vrchat_output_sends_rotation_when_orientation_is_available() -> None:
    transport = FakeTransport()
    output = VRChatOSCOutput(transport_factory=lambda: transport)
    pose = valid_pose(
        (
            Keypoint3D(
                "left_ankle",
                Vec3(0.0, 0.0, 0.0),
                0.9,
                orientation_euler_deg=Vec3(0.0, 90.0, 0.0),
            ),
        )
    )

    output.publish(pose)

    assert len(transport.messages) == 2
    assert read_osc_string(transport.messages[1][0])[0] == (
        "/tracking/trackers/3/rotation"
    )


def test_vrchat_output_requires_recognized_body_joints() -> None:
    output = VRChatOSCOutput(transport_factory=FakeTransport)
    with pytest.raises(ValueError, match="recognized body joints"):
        output.publish(valid_pose(()))


def test_vrchat_output_validates_destination_and_closes_transport() -> None:
    with pytest.raises(ValueError, match="port"):
        VRChatOSCOutput(port=70000)

    transport = FakeTransport()
    output = VRChatOSCOutput(transport_factory=lambda: transport)
    output.close()
    assert transport.closed


def test_tracking_space_transform_applies_origin_yaw_and_scale() -> None:
    transform = TrackingSpaceTransform(
        origin=Vec3(1.0, 0.0, 0.0),
        yaw_degrees=90.0,
        scale=2.0,
    )

    position = transform.position(Vec3(1.0, 0.0, 1.0))
    orientation = transform.orientation(Vec3(0.0, 10.0, 0.0))

    assert position.x == pytest.approx(2.0)
    assert position.y == 0.0
    assert position.z == pytest.approx(0.0)
    assert orientation.y == 100.0


def test_vrchat_output_sends_optional_head_alignment_position() -> None:
    transport = FakeTransport()
    output = VRChatOSCOutput(transport_factory=lambda: transport)
    pose = valid_pose(
        (
            Keypoint3D("head", Vec3(0.0, 1.7, 0.0), 0.9),
        )
    )

    output.publish(pose)

    assert len(transport.messages) == 1
    assert read_osc_string(transport.messages[0][0])[0] == (
        "/tracking/trackers/head/position"
    )


def test_vrchat_output_can_select_conservative_tracker_subset() -> None:
    transport = FakeTransport()
    output = VRChatOSCOutput(
        enabled_tracker_ids=(1, 3, 4),
        transport_factory=lambda: transport,
    )
    pose = valid_pose(
        (
            Keypoint3D("hip", Vec3(0.0, 1.0, 0.0), 0.9),
            Keypoint3D("left_ankle", Vec3(-0.1, 0.0, 0.0), 0.9),
            Keypoint3D("right_ankle", Vec3(0.1, 0.0, 0.0), 0.9),
            Keypoint3D("left_knee", Vec3(-0.1, 0.5, 0.0), 0.9),
        )
    )

    output.publish(pose)

    addresses = [read_osc_string(message)[0] for message, _ in transport.messages]
    assert addresses == [
        "/tracking/trackers/1/position",
        "/tracking/trackers/3/position",
        "/tracking/trackers/4/position",
    ]


def test_vrchat_output_rejects_unknown_tracker_id() -> None:
    with pytest.raises(ValueError, match="selected from 1 through 8"):
        VRChatOSCOutput(enabled_tracker_ids=(9,))
