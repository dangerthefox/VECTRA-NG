# Android phone streaming

VECTRA-NG accepts camera frames over TCP and device telemetry over UDP. The receiver
is independent of the pose detector and can accept multiple phones concurrently.

## Start the Windows receiver

Activate the project environment, then run:

```powershell
.`.venv\Scripts\Activate.ps1
vectra-ng receiver
```

The defaults are TCP **8765** for video and UDP **5005** for telemetry. To use custom
ports or bind only to a trusted LAN interface:

```powershell
vectra-ng receiver --host 0.0.0.0 --tcp-port 8765 --udp-port 5005
```

Allow Python/VECTRA-NG through Windows Defender Firewall on **Private networks only**.
Do not expose these unauthenticated development ports to the public internet. Use a
trusted Wi-Fi network. The receiver prints a status line for each device that reports
telemetry or sends frames. A device is considered disconnected after five seconds
without telemetry or video.

## Wire protocol v1

Both transports can be used independently. A phone should send telemetry regularly
(e.g. once per second) even if the camera is temporarily unavailable.

### TCP video stream

Each frame is sent as one message, with no newline or delimiter between messages:

| Field | Size | Description |
|---|---:|---|
| Magic | 4 bytes | ASCII `VTRF` |
| Header length | 4 bytes | Unsigned big-endian integer |
| Header | variable | UTF-8 JSON object |
| Payload | variable | Exactly `payload_size` bytes |

Example header:

```json
{
  "device_id": "phone_left",
  "timestamp_ns": 1730000000000000000,
  "width": 1280,
  "height": 720,
  "encoding": "jpeg",
  "payload_size": 48321
}
```

Required header fields:
- `device_id`: stable phone/camera identifier, 1–128 characters
- `timestamp_ns`: non-negative capture timestamp in nanoseconds
- `width`, `height`: image dimensions, each 1–16384
- `encoding`: `jpeg`, `jpg`, `png`, `webp`, or `raw`
- `payload_size`: exact number of payload bytes, maximum 32 MiB by default

The receiver reads exact byte counts, so TCP packet boundaries do not matter. A
malformed header, unsupported encoding, or incomplete payload rejects that connection.
The receiver does not decode or infer image content yet; it exposes each frame as a
`VideoFrame` whose payload is `{"encoding": "...", "data": bytes}`.

### UDP telemetry

Send one UTF-8 JSON object per datagram:

```json
{
  "device_id": "phone_left",
  "state": "streaming",
  "fps": 29.9,
  "battery": 87,
  "width": 1280,
  "height": 720
}
```

Only `device_id` is required. `state` values `streaming` and `connected` map to
streaming; `disconnected` and `stopped` map to disconnected; other states map to
degraded. Additional telemetry fields are retained in the in-memory device record.

## Python integration

```python
import asyncio
from vectra.cameras.android_receiver import AndroidStreamReceiver

async def main():
    receiver = AndroidStreamReceiver()
    await receiver.start()
    try:
        while True:
            frame = await receiver.next_frame()
            encoded_image = frame.payload["data"]
            print(frame.camera_id, frame.width, frame.height, len(encoded_image))
    finally:
        await receiver.close()

asyncio.run(main())
```

The frame queue is bounded (8 frames by default). When full, the oldest frame is
dropped to prioritize low latency. The health snapshot includes device status,
reported FPS, and queue-drop counts. Capture timestamps remain in the phone's clock
domain; clock synchronization and cross-camera timestamp alignment are a later
calibration/synchronization milestone.

## Android companion app

The repository includes a complete initial CameraX companion app in `android/app`.
It provides a live preview, front/rear camera switching, saved PC host and TCP/UDP
ports, a unique device ID per phone, start/stop controls, connection status, measured
send FPS, and battery telemetry.

The app captures JPEG frames at 960×540 with quality 72 and targets 15 FPS. Actual
frame rate depends on the phone camera, thermal state, and Wi-Fi/PC throughput. The
sender uses a bounded one-frame network queue: when the network falls behind, stale
frames are dropped instead of allowing latency to grow without limit. TCP reconnect
uses bounded exponential backoff. Network I/O runs separately from CameraX capture
and the Android UI thread.

The app requests the Android camera permission at runtime and uses the manifest's
Internet permission for networking. Connection settings are saved locally. Each
phone should use a distinct device ID, such as `phone_left` and `phone_right`.

APK builds run through the manual **Android APK** GitHub Actions workflow on the
repository's self-hosted Windows runner. No local Android Studio or Gradle install
is required. Open the repository Actions tab, select **Android APK**, choose
`feature/android-streaming`, and start a new workflow run. Download the
`vectra-camera-debug-apk` artifact when the run succeeds.

For Windows, find the PC's LAN IPv4 address with `ipconfig`. Both phone and PC
must be on the same reachable network. Permit inbound TCP 8765 and UDP 5005
through Windows Defender Firewall for Private networks. The receiver has no
authentication or encryption in this development milestone; use a trusted LAN.
