# Android camera streaming protocol

VECTRA-NG accepts Android camera clients over TCP. The desktop application
starts the receiver on `0.0.0.0:8765` by default and automatically registers a
camera when its handshake succeeds.

## Network requirements
- Phone and PC must be on the same LAN/Wi-Fi network.
- Connect to the PC's LAN IPv4 address and TCP port `8765`.
- Allow VECTRA-NG through Windows Firewall on a private network.
- The protocol is plain TCP, not encrypted. Do not expose this port to the
  public internet. Configure an authentication token when operating on a
  network you do not fully trust.
- Install the vision dependencies on the PC so JPEG frames can be decoded:
  `python -m pip install -e ".[vision]" `.

## Handshake

The phone opens a TCP connection and sends one UTF-8 JSON object followed by
a newline:

```json
{
  "type": "hello",
  "protocol_version": 1,
  "device_id": "phone_left",
  "name": "Left Phone",
  "token": "optional-shared-token"
}
```

`device_id` must be unique and contain only letters, numbers, underscore,
period, or hyphen. The token field is required only when the desktop hub is
configured with an authentication token.

The PC responds with:

```json
{"type":"ready","protocol_version":1}
```

## Frame packets

Every frame is sent as:

1. 4-byte unsigned big-endian JSON-header length
2. JSON header bytes (maximum 4096 bytes)
3. JPEG image payload (maximum 16 MiB by default)

Example header:

```json
{
  "sequence": 42,
  "payload_size": 183204,
  "encoding": "jpeg",
  "width": 960,
  "height": 540,
  "rotation_degrees": 90,
  "mirror_horizontal": false
}
```

The payload must contain exactly `payload_size` bytes. Send frames in sequence
order. `rotation_degrees` is optional and accepts 0, 90, 180, or 270;
`mirror_horizontal` is optional and defaults to false. The hub applies both
transforms while decoding on the receiver thread, keeping the desktop preview
thread free of JPEG decode work. The server keeps a small latest-frame queue
and drops older queued frames when the phone sends faster than tracking can
consume them.

## Timing notes

The receiver timestamps each frame with the PC's monotonic clock immediately
after the complete JPEG payload arrives. This keeps timestamps comparable between
phones, but Wi-Fi transport jitter contributes to measured camera skew.
A later protocol revision can add clock-offset estimation and capture-time
synchronization. The current synchronizer rejects frame groups whose measured
skew exceeds its configured limit (20 ms by default).

## Disconnect behavior

When a phone disconnects, VECTRA-NG marks its camera source disconnected and
removes it from the camera manager. Reconnect using the same `device_id` to
register it again. A disconnected stream is never treated as a live camera.

## Android client app

The repository includes a CameraX phone client under `android-client/`. It
shows a camera preview while the desktop connection is being established,
compresses frames to JPEG, and streams them using this protocol. It defaults
to 960×540 analysis at about 15 FPS (latest-frame pacing) and supports front/
back lens switching plus optional horizontal mirroring.

Build the debug APK with Java 17, Android SDK 35, and Gradle 8.9:

```powershell
gradle -p android-client :app:assembleDebug
```

The APK is written to
`android-client/app/build/outputs/apk/debug/app-debug.apk`. GitHub Actions
also builds the APK and publishes it as the `vectra-camera-debug-apk` artifact.
