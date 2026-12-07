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

## Android sender implementation

A reusable Android Kotlin sender is included at
`android/app/src/main/java/com/vectra/ng/streaming/VectraStreamClient.kt`.
It uses Android's built-in `org.json`, `Socket`, `DatagramSocket`, and
`SystemClock` APIs; it does not require a third-party networking library.

Add this permission to the app manifest:

```xml
<uses-permission android:name="android.permission.INTERNET" />
```

Example integration from a background executor or camera worker:

```kotlin
val sender = VectraStreamClient(
    host = "192.168.40.148", // Windows PC's Wi-Fi/LAN IPv4 address
    deviceId = "phone_left"
)
try {
    sender.connect()
    sender.sendTelemetry(state = "streaming", fps = 30.0)
    // For each JPEG produced by CameraX or another camera pipeline:
    sender.sendJpeg(jpegBytes, width = 1280, height = 720)
} finally {
    sender.close()
}
```

Network calls must run off the Android UI thread. Reconnect by calling
`connect()` again after a failed TCP write; the caller should use a bounded
retry/backoff policy and continue sending UDP status when possible. The sample
sender intentionally accepts JPEG bytes from the camera pipeline instead of
owning CameraX lifecycle, so it can be integrated into an existing Android
camera app without forcing a particular preview/capture implementation.

For Windows, find the PC's LAN IPv4 address with `ipconfig`. Both phone and PC
must be on the same reachable network. Permit inbound TCP 8765 and UDP 5005
through Windows Defender Firewall for Private networks. The receiver has no
authentication or encryption in this development milestone; use a trusted LAN.
