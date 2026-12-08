# Android and IP camera setup

VECTRA-NG accepts two wireless Android camera paths:

## VECTRA Camera app (recommended)

1. Install the VECTRA Camera APK built by the repository's manual Android workflow.
2. Put the phone and Windows PC on the same Wi-Fi network.
3. Open VECTRA-NG → Cameras and copy the displayed PC LAN address and TCP port (default `8765`).
4. Enter that address in VECTRA Camera, choose a unique device ID, then tap **Connect & Stream**.
5. Use **Switch camera** for front/back lenses and **Mirror image** when the preview needs horizontal mirroring.

The native app sends individual JPEG frames over the existing length-prefixed TCP protocol. It uses a latest-frame queue, 960×540 analysis, roughly 15 FPS pacing, and JPEG quality 72 to favor fresh frames over a growing latency backlog. The hub applies the orientation and mirror metadata before exposing frames to tracking.

## Existing Android IP camera apps (MJPEG)

An Android IP camera app can be used instead of the VECTRA Camera app:

1. Install an IP camera app that exposes an HTTP MJPEG stream (for example, IP Webcam).
2. Start its MJPEG server on the phone and note the phone's LAN address and stream port.
3. In VECTRA-NG → Cameras, use **Add an IP Camera · MJPEG**.
4. Enter a unique camera ID and the stream URL. For IP Webcam, the common URL is:

   `http://PHONE-IP:8080/video`

5. Select the new camera and add its preview.

Keep the phone and PC on the same LAN. The IP camera stream must be reachable from the PC; use the app's actual MJPEG URL if it differs. Basic-authenticated MJPEG URLs can be configured through the source API; the camera page currently accepts a URL only.

## Camera setup profiles and diagnostics

The Cameras page can export the current camera setup to a versioned JSON file and import it later.

- MJPEG/IP camera profiles restore the camera ID, display name, and stream URL.
- USB camera profiles restore the configured OpenCV camera index.
- Android phone entries preserve their device IDs and connection type; phones reconnect through the VECTRA Camera app when they connect to the hub.
- The export also records the Android hub TCP port and the native app's preferred 960×540, 15 FPS, quality-72 stream settings.
- URL user information and query parameters with common credential names are excluded from exports. Review exported URLs before sharing them.
- Live diagnostics show source type, connection status, observed FPS, age of the last received frame, and dropped-frame count.

Profiles do not contain calibration data or camera passwords. Importing a profile registers USB/IP camera sources but does not automatically start their streams.

## HTTPS certificate fingerprint approval

For HTTPS MJPEG URLs with a self-signed or otherwise untrusted certificate, VECTRA reads the server certificate and displays its SHA-256 fingerprint. The user must explicitly choose **Accept fingerprint** or **Reject**.

- Accepting trusts only that exact certificate fingerprint for that camera source during the current VECTRA app session.
- On the accepted connection, VECTRA checks the peer certificate against the approved SHA-256 fingerprint before reading video.
- If the certificate changes, the connection is rejected instead of silently trusting the replacement.
- Rejecting leaves the stream disconnected.
- The fingerprint is shown in uppercase hexadecimal. Compare it with a fingerprint obtained through a trusted, separate channel when possible.
- This is certificate pinning, not a way to make an unknown server safe. Only accept certificates belonging to a camera/server you control or otherwise trust.

## Notes

- Use a different camera ID for every phone/source.
- Prefer 5 GHz Wi-Fi where available and keep the access point close to the cameras.
- Do not use a public/untrusted network for an unauthenticated camera stream.
- MJPEG IP-camera ingestion decodes the newest queued JPEG frame and drops stale frames rather than building latency.
