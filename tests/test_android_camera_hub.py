from __future__ import annotations

import json
import socket
import struct
import time
from typing import Any

import pytest

from vectra.cameras.android import AndroidCameraHub, NetworkCameraSource
from vectra.cameras.base import CameraNotRunningError
from vectra.cameras.manager import CameraManager


class FakeNumpy:
    uint8 = "uint8"

    def frombuffer(self, payload: bytes, dtype: Any) -> bytes:
        return payload


class FakeCV2:
    IMREAD_COLOR = 1
    ROTATE_90_CLOCKWISE = 90
    ROTATE_180 = 180
    ROTATE_90_COUNTERCLOCKWISE = 270

    def imdecode(self, encoded: bytes, flags: int) -> dict[str, Any]:
        return {"payload": encoded}

    def rotate(self, image: dict[str, Any], code: int) -> dict[str, Any]:
        return {"payload": image["payload"], "rotation": code}

    def flip(self, image: dict[str, Any], code: int) -> dict[str, Any]:
        return {"payload": image["payload"], "mirror": code}


def test_network_camera_source_keeps_latest_frames_and_counts_drops() -> None:
    source = NetworkCameraSource(
        "phone_left",
        "Phone Left",
        queue_size=1,
        cv2_module=FakeCV2(),
        numpy_module=FakeNumpy(),
    )
    source.push_jpeg(1, b"old")
    source.push_jpeg(2, b"new")

    assert source.dropped_frames == 1
    with pytest.raises(CameraNotRunningError):
        source.read()

    source.open()
    frame = source.read()

    assert frame is not None
    assert frame.sequence == 2
    assert frame.image == {"payload": b"new"}


def test_android_hub_accepts_phone_and_registers_camera() -> None:
    manager = CameraManager()
    hub = AndroidCameraHub(
        manager,
        host="127.0.0.1",
        port=0,
        auth_token="test-token",
        cv2_module=FakeCV2(),
        numpy_module=FakeNumpy(),
    )
    hub.start()
    client = socket.create_connection(("127.0.0.1", hub.bound_port), timeout=2.0)
    reader = client.makefile("rb")
    try:
        hello = {
            "type": "hello",
            "protocol_version": 1,
            "device_id": "phone_left",
            "name": "Left Phone",
            "token": "test-token",
        }
        client.sendall(json.dumps(hello).encode("utf-8") + b"\n")
        response = json.loads(reader.readline())
        assert response["type"] == "ready"
        assert manager.camera_ids == ("phone_left",)

        payload = b"fake-jpeg-data"
        header = json.dumps(
            {
                "sequence": 7,
                "payload_size": len(payload),
                "encoding": "jpeg",
                "width": 640,
                "height": 480,
            }
        ).encode("utf-8")
        client.sendall(struct.pack(">I", len(header)) + header + payload)
        manager.start("phone_left")

        frame = None
        for _ in range(100):
            frame = manager.read("phone_left")
            if frame is not None:
                break
            time.sleep(0.01)

        assert frame is not None
        assert frame.sequence == 7
        assert frame.image == {"payload": payload}
    finally:
        reader.close()
        client.close()
        hub.stop()


def test_android_hub_rejects_wrong_authentication_token() -> None:
    manager = CameraManager()
    hub = AndroidCameraHub(manager, host="127.0.0.1", port=0, auth_token="secret")
    hub.start()
    client = socket.create_connection(("127.0.0.1", hub.bound_port), timeout=2.0)
    try:
        hello = {
            "type": "hello",
            "protocol_version": 1,
            "device_id": "phone_bad",
            "token": "wrong",
        }
        client.sendall(json.dumps(hello).encode("utf-8") + b"\n")
        client.settimeout(2.0)
        assert client.recv(1) == b""
        assert manager.camera_ids == ()
    finally:
        client.close()
        hub.stop()


def test_android_camera_source_applies_camera_rotation() -> None:
    source = NetworkCameraSource(
        "phone_right",
        "Phone Right",
        cv2_module=FakeCV2(),
        numpy_module=FakeNumpy(),
    )
    source.push_jpeg(3, b"jpeg", rotation_degrees=90)
    source.open()

    frame = source.read()

    assert frame is not None
    assert frame.image == {"payload": b"jpeg", "rotation": 90}
    assert frame.rotation_degrees == 0


def test_android_camera_source_applies_horizontal_mirroring() -> None:
    source = NetworkCameraSource(
        "phone_front",
        "Front Phone",
        cv2_module=FakeCV2(),
        numpy_module=FakeNumpy(),
    )
    source.push_jpeg(4, b"jpeg", mirror_horizontal=True)
    source.open()

    frame = source.read()

    assert frame is not None
    assert frame.image == {"payload": b"jpeg", "mirror": 1}
