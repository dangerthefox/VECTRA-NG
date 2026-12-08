# VECTRA-NG

**A modular, multi-camera motion-capture studio for real-time 3D tracking and VR integration.**

VECTRA-NG separates camera acquisition, synchronization, calibration, pose estimation, multi-camera fusion, skeletal solving, recording, and output adapters into independently testable subsystems.

> Current milestone: desktop studio shell, USB and Android camera acquisition, calibration solvers and profile storage, native 2D-to-3D pose pipeline, provider foundation, and gated VRChat OSC position output. The calibration wizard, temporal skeleton solver, SteamVR driver, and complete runtime controls are still in progress.

## Design goals
- Windows and Linux first, with macOS compatibility in mind
- USB, native Android TCP/JPEG, and HTTP MJPEG IP-camera sources behind one camera interface
- Pluggable tracking providers: VECTRA Native and external engines such as Driver4VR
- Explicit calibration, synchronization, and tracking health
- No live tracking output until a fresh, valid fused 3D pose exists
- Optional AI and hardware dependencies; core tests need no camera or GPU
- VRChat OSC and other integrations isolated behind output adapters

## Architecture
```text
src/vectra/
  app/          Application lifecycle and composition
  cameras/      USB and Android sources, discovery, synchronization
  calibration/ Intrinsics, marker extrinsics, profile persistence
  tracking/     YOLO 2D pose, triangulation, multi-camera fusion
  providers/    Provider contracts, native engine, Driver4VR adapter
  skeleton/     Skeleton model, constraints, IK
  outputs/      Gated VRChat OSC and future adapters
  recording/    Takes, playback, export
  core/         Events, models, state, interfaces, output safety gate
  ui/           PySide6 desktop studio
android-client/ CameraX phone app that streams JPEG frames to the desktop
```

## Install and launch (Windows PowerShell)
```powershell
python -m pip install -e ".[ui,dev]"
python -m pip install -e ".[vision]"  # OpenCV, ArUco, and YOLO support
vectra-ng
# equivalent:
python -m vectra.app
```

The editable install also creates a `vectra` alias. If Windows resolves an
unrelated executable named `vectra.exe`, use the unique `vectra-ng` command.

## Desktop studio
The PySide6 desktop shell contains Dashboard, Cameras, Calibration, Tracking,
Trackers, Providers, Output, and Settings pages. The Cameras page uses one
shared camera manager for local webcams and connected Android phones. It includes
versioned JSON camera setup import/export and live per-camera FPS, frame-age,
connection, and dropped-frame diagnostics. The
Android TCP hub listens on port 8765 by default; phones and the PC must be on
the same LAN, and Windows Firewall must allow the app on a private network.

Install `.[vision]` for OpenCV JPEG decoding, camera capture, ArUco detection,
and the optional Ultralytics pose model adapter. YOLO weights must be supplied
as a local file; VECTRA does not silently download a model at runtime.

## Android camera client
A CameraX phone client is included in `android-client/`. It previews the phone
camera and streams JPEG frames over the documented protocol.

- The APK is built on the registered Windows self-hosted GitHub Actions runner.
- Build environment: Java 17, Android SDK 35, and Gradle 8.9.
- Run the **Android camera client** workflow manually from the GitHub Actions
  tab when an APK build is intentionally wanted.
- APK output: `android-client/app/build/outputs/apk/debug/app-debug.apk`.
- Successful runs upload the `vectra-camera-debug-apk` artifact.
- Normal pushes and pull requests do not trigger APK compilation.
- Protocol and connection instructions: [docs/ANDROID_CAMERA_PROTOCOL.md](docs/ANDROID_CAMERA_PROTOCOL.md).
- Native app supports front/back camera switching and horizontal mirroring; it prioritizes fresh frames at 960×540 and about 15 FPS.
- Third-party Android IP camera apps can connect through their HTTP MJPEG stream URL. See [docs/ANDROID_AND_IP_CAMERAS.md](docs/ANDROID_AND_IP_CAMERAS.md).

## GitHub Actions build policy
VECTRA-NG uses the project's registered **Windows self-hosted runner** for CI
and Android compilation. Workflows are manual-only (`workflow_dispatch`):
pushing commits or opening pull requests must not start builds automatically.
When the project is ready for a deliberate verification/build pass, start the
CI and Android workflows manually from the Actions tab. The runner must have
the standard `self-hosted`, `Windows`, and `X64` labels.

## Native tracking and calibration
The native foundation includes:
- OpenCV local camera discovery and capture
- Android TCP/JPEG ingestion with bounded latest-frame queues, rotation/mirror metadata, and disconnect handling
- HTTP MJPEG ingestion for Android IP camera apps, with a background reader and stale-frame dropping
- Timestamp-skew validation across camera observations
- ArUco detection for a 4x4 headset dictionary and 6x6 room-marker dictionary
- Chessboard intrinsic calibration and marker-based camera-to-room extrinsics
- Versioned JSON calibration profile storage
- Optional YOLO 2D human pose detection
- Calibrated multi-view triangulation with reprojection-error checks
- Confidence-aware pose fusion and a native tracking provider worker

The current subject selector refuses to guess when multiple people appear in
one camera. Temporal filtering, cross-camera identity association, skeleton
anatomical constraints, IK, and the full calibration wizard are still in progress. The native postprocessor smooths joint positions over time, derives hip/chest/limb tracker orientations, and can estimate headset position and rotation from a configured 4x4 ArUco marker using calibrated camera poses.

## Outputs and safety
VRChat OSC tracker position messages are implemented behind
`LiveOutputGate`. The adapter supports tracker IDs 1–8, optional head
alignment, room-origin/yaw/scale transforms, and selecting a subset of
trackers. The gate requires valid calibration, synchronized 3D observations,
positive quality, a timestamp no more than 250 ms old, and no more than 50 ms
into the future. Tracker rotations are sent when the postprocessor can derive a segment orientation. The current solver does not yet provide full anatomical constraints or headset-marker orientation. See [docs/VRCHAT_OSC.md](docs/VRCHAT_OSC.md).

The room coordinate system must be aligned to the VRChat tracking space before
enabling live output. SteamVR driver output and full output configuration are
not yet implemented.

## Driver4VR integration status
The Driver4VR adapter detects the installation, reports process status, and
supports opt-in launch management. VECTRA does not yet ingest Driver4VR poses;
a supported pose-data transport must be verified before claiming live hybrid
fusion. See [docs/DRIVER4VR_INTEGRATION.md](docs/DRIVER4VR_INTEGRATION.md).

## Development credits and AI disclosure

VECTRA-NG's software implementation is being developed with **OpenAI ChatGPT (GPT-6) as an AI coding contributor**. ChatGPT has generated and revised substantial portions of the application code, provider integrations, camera and tracking components, tests, documentation, and project website through the development process.

The human project maintainer directs the product vision, requirements, architecture decisions, hardware choices, testing, and acceptance of changes. AI-generated code is reviewed and tested as part of the project workflow; this disclosure does not imply that every feature is complete or independently verified. See [docs/AI_CONTRIBUTIONS.md](docs/AI_CONTRIBUTIONS.md) for details.

## Roadmap
See [docs/ROADMAP.md](docs/ROADMAP.md) for detailed completed and pending milestones.
