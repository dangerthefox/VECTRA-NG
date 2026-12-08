# VECTRA-NG

**A modular, multi-camera motion-capture studio for real-time 3D tracking and VR integration.**

VECTRA-NG is a clean-slate successor to VECTRA. It separates camera acquisition, synchronization, calibration, pose estimation, multi-camera fusion, skeletal solving, recording, and output adapters into independently testable subsystems.

> Connectivity milestone: VECTRA-NG now includes a multi-device Android TCP frame receiver and UDP telemetry listener. Camera decoding, calibration, pose tracking, and VR output remain staged milestones.

## Design goals
- Windows and Linux first, with macOS compatibility in mind
- USB, IP, and Android camera sources behind one camera interface
- Explicit calibration, synchronization, and tracking health
- No live tracking output until a fresh, valid fused 3D pose exists
- Optional AI and hardware dependencies; core tests need no camera or GPU
- VRChat OSC and other integrations isolated behind output adapters

## Architecture
```text
src/vectra/
  app/          Application lifecycle and composition
  cameras/      Camera sources, discovery, synchronization
  calibration/ Intrinsics, extrinsics, room coordinate system
  tracking/     2D pose, triangulation, fusion
  skeleton/     Skeleton model, constraints, IK
  outputs/      VRChat OSC and future adapters
  recording/    Takes, playback, export
  core/         Events, models, state, interfaces
  ui/           Desktop user interface
```

## Quick start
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

Install optional desktop UI: `python -m pip install -e ".[ui]"`.
Install optional computer-vision stack: `python -m pip install -e ".[vision]"`.

## Core validity invariant
A detector returning keypoints does not make a pose safe to publish. Live output requires valid room calibration, synchronized observations, a non-empty 3D pose, and positive quality. The output gate enforces this at the adapter boundary.

## Roadmap
- [x] Clean package layout and typed core contracts
- [x] Calibration-aware live-output safety gate
- [x] Unit-test and CI foundation
- [ ] USB/IP camera capture and device diagnostics
- [x] Android TCP frame receiver and UDP telemetry listener
- [ ] Intrinsic and shared-marker extrinsic calibration
- [ ] Multi-camera triangulation and pose fusion
- [ ] Skeleton constraints, IK, and floor alignment
- [ ] VRChat OSC, then Resonite and SlimeVR adapters
- [ ] Recording, playback, export, and full studio UI

Run `vectra-ng receiver` to start the Android receiver. See [Android streaming protocol](docs/ANDROID_STREAMING.md), [architecture](docs/ARCHITECTURE.md), and [roadmap](docs/ROADMAP.md).
