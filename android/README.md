# VECTRA Camera for Android

This is the Android companion app for VECTRA-NG's v1 phone-camera stream receiver.

## Features

- CameraX live preview with front/rear camera switching
- Configurable PC IPv4/hostname, TCP video port, UDP telemetry port and stable device ID
- TCP JPEG frame streaming using the existing `VTRF` length-prefixed protocol
- UDP heartbeat telemetry with device state, measured FPS and battery percentage
- Bounded exponential reconnect after a failed video connection
- Persistent connection settings
- 960×540 JPEG capture at quality 72, targeting 15 frames per second (actual rate depends on the phone and network)

## Build an APK

APK builds are intentionally performed on the repository's self-hosted Windows GitHub Actions runner.

1. Open the repository's **Actions** tab.
2. Select **Android APK**.
3. Select **Run workflow** on branch `feature/android-streaming`.
4. Wait for the `build-apk` job to finish.
5. Download the `vectra-camera-debug-apk` artifact from the completed run. It contains `app-debug.apk`.

The workflow is manual-only; ordinary commits do not start an APK build. The runner must have the `self-hosted`, `Windows`, and `X64` labels and network access to download the Android SDK and Gradle dependencies.

## Connect to VECTRA-NG on Windows

1. Start the desktop receiver: `vectra-ng receiver --host 0.0.0.0 --tcp-port 8765 --udp-port 5005`.
2. Find the PC's LAN IPv4 address with `ipconfig`.
3. Put the PC and phone on the same trusted Wi-Fi/LAN.
4. Allow the VECTRA receiver through Windows Defender Firewall on Private networks for TCP 8765 and UDP 5005.
5. Install and open VECTRA Camera. Enter the PC address and choose a unique device ID for each phone (for example, `phone_left` and `phone_right`).
6. Grant camera permission, check the preview, then tap **START STREAM**.

The receiver currently has no authentication or encryption. Use a trusted private network and do not forward these ports to the public internet.

## Notes

- The app streams captured JPEG frames over TCP; it does not use HTTP MJPEG.
- Camera preview and capture require Android camera permission. Network access uses Android's normal Internet permission.
- This is an initial functional companion app. Background streaming while the app is closed, QR-based pairing, advanced exposure controls, and synchronized multi-phone clock calibration are future improvements.
