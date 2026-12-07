# VECTRA-NG

**A modern, camera-first full-body tracking studio for desktop VR.**

VECTRA-NG is a clean-slate successor to VECTRA. Its product direction is an expanded, Driver4VR-inspired studio: familiar device-to-tracking workflow, with a clearer dashboard, stronger calibration and tracking diagnostics, modular camera sources, and a safety-first output pipeline. It is not a Driver4VR clone.

## Product scope

**In scope**
- Windows and Linux desktop application, with macOS compatibility considered
- USB webcams, network/IP cameras, and Android phone cameras
- Two or more camera support, with synchronization and multi-view 3D reconstruction
- Marker-assisted room calibration and camera calibration
- 2D pose estimation, 3D fusion, skeleton solving, filtering, and floor alignment
- VRChat OSC as the first live output
- Device diagnostics, session recording, playback, and export

**Out of scope for this camera-first release**
- IMU-only body tracking
- Native SlimeVR tracker hardware support
- SteamVR tracker-driver implementation
- Treating arbitrary external tracker hardware as a camera input

These may be considered as separate future integrations, but they must not complicate the camera pipeline or delay the camera-first product.

## Studio layout

The desktop application is organized around these workspaces:

1. **Dashboard** — overall readiness, connected device count, camera health, calibration state, tracking quality, and output lock reason.
2. **Devices** — discovery, pairing, connection, reconnect behavior, and per-device diagnostics.
3. **Cameras** — camera list, live preview, resolution/FPS/exposure controls, and source status.
4. **Calibration** — intrinsics, shared-marker extrinsics, room origin, floor plane, quality visualization, and saved calibration profiles.
5. **Tracking** — detector selection, per-camera observations, fused 3D skeleton, confidence, latency, and filtering controls.
6. **VR Integration** — VRChat OSC configuration, tracker/joint mapping, output preview, and explicit start/stop controls.
7. **Recording** — session capture, timeline, playback, and export.
8. **Settings** — performance, profiles, network, diagnostics, and application preferences.

## Architecture

```text
src/vectra/
  app/          Startup, dependency wiring, commands, lifecycle
  core/         Domain models, events, state, interfaces, validity rules
  devices/      Discovery, registry, pairing, health, reconnect policy
  cameras/      USB/IP/Android sources, frame transport, timestamps
  sync/         Clock alignment, frame grouping, freshness checks
  calibration/  Intrinsics, extrinsics, room frame, floor plane, profiles
  vision/       Marker detection and pluggable 2D pose detectors
  tracking/     Correspondence, triangulation, multi-view fusion, filtering
  skeleton/     Body model, joint constraints, IK, floor alignment
  outputs/      VRChat OSC and future protocol adapters
  recording/    Session format, capture, playback, export
  ui/           Dashboard and studio workspaces; presentation only
```

The UI issues commands and displays application state; it does not own tracking algorithms. Camera and vision dependencies remain optional so core tests can run without cameras or a GPU.

## Runtime pipeline

```text
USB / IP / Android cameras
          ↓
Device registry + timestamped frame ingestion
          ↓
Clock alignment + synchronized frame groups
          ↓
Per-camera marker and 2D body-pose observations
          ↓
Calibration-aware multi-view triangulation
          ↓
Confidence fusion + temporal filtering
          ↓
Skeleton constraints + IK + floor alignment
          ↓
Validated body pose
       ↙       ↘
 Recording   VRChat OSC output
```

## Safety invariant

Detected keypoints are not a valid full-body pose. Live output remains locked until the system has valid room calibration, sufficiently synchronized and fresh observations from the required cameras, a non-empty reconstructed 3D pose, and acceptable pose quality. The output gate is enforced outside the UI and cannot be bypassed by a screen or adapter.

## Development

Python 3.11–3.14.

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest
vectra-ng
```

Install the optional desktop UI with `python -m pip install -e ".[ui]"` and the optional computer-vision stack with `python -m pip install -e ".[vision]"`.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for subsystem contracts and [docs/ROADMAP.md](docs/ROADMAP.md) for implementation milestones.
