import asyncio
import json
import struct

import pytest

from vectra.cameras.android_receiver import AndroidStreamReceiver
from vectra.core.models import DeviceStatus


def test_tcp_frame_is_received_and_exposed_as_video_frame():
    async def scenario():
        receiver = AndroidStreamReceiver(host="127.0.0.1", tcp_port=0, udp_port=0)
        await receiver.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", receiver.bound_tcp_port)
            payload = b"fake-jpeg-frame"
            header = {
                "device_id": "phone_left",
                "timestamp_ns": 123456,
                "width": 640,
                "height": 480,
                "encoding": "jpeg",
                "payload_size": len(payload),
            }
            encoded = json.dumps(header).encode()
            writer.write(struct.pack("!4sI", b"VTRF", len(encoded)) + encoded + payload)
            await writer.drain()
            frame = await receiver.next_frame(timeout=1)
            assert frame.camera_id == "phone_left"
            assert frame.timestamp_ns == 123456
            assert frame.width == 640
            assert frame.height == 480
            assert frame.payload == {"encoding": "jpeg", "data": payload}
            health = receiver.device_health()
            assert health[0].status is DeviceStatus.STREAMING
            writer.close()
            await writer.wait_closed()
            await reader.read()
        finally:
            await receiver.close()

    asyncio.run(scenario())


def test_udp_telemetry_updates_device_health():
    async def scenario():
        receiver = AndroidStreamReceiver(host="127.0.0.1", tcp_port=0, udp_port=0)
        await receiver.start()
        try:
            loop = asyncio.get_running_loop()
            transport, _ = await loop.create_datagram_endpoint(
                asyncio.DatagramProtocol,
                remote_addr=("127.0.0.1", receiver.bound_udp_port),
            )
            transport.sendto(json.dumps({
                "device_id": "phone_right", "state": "streaming", "fps": 29.8,
                "battery": 87,
            }).encode())
            await asyncio.sleep(0.02)
            health = receiver.device_health()
            assert len(health) == 1
            assert health[0].camera_id == "phone_right"
            assert health[0].status is DeviceStatus.STREAMING
            assert health[0].fps == 29.8
            transport.close()
        finally:
            await receiver.close()

    asyncio.run(scenario())


def test_invalid_telemetry_is_ignored():
    async def scenario():
        receiver = AndroidStreamReceiver(host="127.0.0.1", tcp_port=0, udp_port=0)
        await receiver.start()
        try:
            receiver.handle_telemetry(b"not-json", ("127.0.0.1", 1))
            receiver.handle_telemetry(b'{"state":"streaming"}', ("127.0.0.1", 1))
            assert receiver.device_health() == ()
        finally:
            await receiver.close()

    asyncio.run(scenario())


def test_receiver_close_closes_active_tcp_clients():
    async def scenario():
        receiver = AndroidStreamReceiver(host="127.0.0.1", tcp_port=0, udp_port=0)
        await receiver.start()
        reader, writer = await asyncio.open_connection("127.0.0.1", receiver.bound_tcp_port)
        await asyncio.sleep(0.02)
        await receiver.close()
        assert await asyncio.wait_for(reader.read(), timeout=1) == b""
        writer.close()
        await writer.wait_closed()

    asyncio.run(scenario())


def test_queue_drop_is_attributed_to_the_frame_that_was_dropped():
    async def scenario():
        receiver = AndroidStreamReceiver(
            host="127.0.0.1", tcp_port=0, udp_port=0, queue_size=1
        )
        await receiver.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", receiver.bound_tcp_port)
            for timestamp in (1, 2):
                payload = f"frame-{timestamp}".encode()
                header = {
                    "device_id": "phone_left",
                    "timestamp_ns": timestamp,
                    "width": 640,
                    "height": 480,
                    "encoding": "jpeg",
                    "payload_size": len(payload),
                }
                encoded = json.dumps(header).encode()
                writer.write(struct.pack("!4sI", b"VTRF", len(encoded)) + encoded + payload)
                await writer.drain()
            deadline = asyncio.get_running_loop().time() + 1
            while (
                receiver.devices.get("phone_left") is None
                or receiver.devices["phone_left"].frames_received < 2
            ):
                if asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError("Receiver did not process both test frames")
                await asyncio.sleep(0.001)
            frame = await receiver.next_frame(timeout=1)
            assert frame.timestamp_ns == 2
            assert receiver.devices["phone_left"].dropped_frames == 1
            writer.close()
            await writer.wait_closed()
            await reader.read()
        finally:
            await receiver.close()

    asyncio.run(scenario())


def test_boolean_values_are_not_accepted_as_numeric_frame_fields():
    async def scenario():
        receiver = AndroidStreamReceiver(host="127.0.0.1", tcp_port=0, udp_port=0)
        await receiver.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", receiver.bound_tcp_port)
            payload = b"x"
            header = {
                "device_id": "phone_left",
                "timestamp_ns": True,
                "width": 640,
                "height": 480,
                "encoding": "jpeg",
                "payload_size": len(payload),
            }
            encoded = json.dumps(header).encode()
            writer.write(struct.pack("!4sI", b"VTRF", len(encoded)) + encoded + payload)
            await writer.drain()
            await asyncio.sleep(0.02)
            assert receiver.frames.empty()
            assert receiver.devices["phone_left"].status is DeviceStatus.ERROR
            writer.close()
            await writer.wait_closed()
            await reader.read()
        finally:
            await receiver.close()

    asyncio.run(scenario())


def test_start_rolls_back_tcp_listener_when_udp_bind_fails():
    async def scenario():
        loop = asyncio.get_running_loop()
        blocker, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, local_addr=("127.0.0.1", 0)
        )
        blocked_port = blocker.get_extra_info("sockname")[1]
        receiver = AndroidStreamReceiver(
            host="127.0.0.1", tcp_port=0, udp_port=blocked_port
        )
        try:
            with pytest.raises(OSError):
                await receiver.start()
            assert receiver._server is None
        finally:
            blocker.close()

        await asyncio.sleep(0.05)
        await receiver.start()
        await receiver.close()

    asyncio.run(scenario())
