# VECTRA-NG

**A modular, multi-camera motion-capture studio for real-time 3D tracking and VR integration.**

VECTRA-NG separates camera acquisition, synchronization, calibration, pose estimation, multi-camera fusion, skeletal solving, recording, and output adapters into independently testable subsystems.

> Current milestone: desktop studio shell, local camera discovery/preview, provider foundation, and live-output safety gate. Calibrated reconstruction and live VR tracking are not yet implemented.

## Design goals
- Windows and Linux first, with macOS compatibility in mind
- USB, IP, and Android camera sources behind one camera interface
- Pluggable tracking providers: VECTRA Native and external engines such as Driver4VR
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
  providers/    Provider contracts, registry, manager, Driver4VR adapter
  skeleton/     Skeleton model, constraints, IK
  outputs/      VRChat OSC and future adapters
  recording/    Takes, playback, export
  core/         Events, models, state, interfaces
  ui/           PySide6 desktop studio
```

## Install and launch (Windows PowerShell)
```powershell
python -m pip install -e ".[ui,dev]"
python -m pip install -e ".[vision]"  # enables local camera preview
vectra-ng
# equivalent:
python -m vectra.app
```

The `vectra` command is also installed as an alias by the editable package install. If Windows resolves an older unrelated `vectra.exe`, use `vectra-ng` or reinstall the project with `python -m pip install -e .`.

## Desktop UI
The desktop shell includes Dashboard, Cameras, Calibration, Tracking, Trackers, Providers, Output, and Settings pages. The Cameras page uses the shared camera manager for local discovery and preview. The native camera layer now has source contracts, OpenCV capture, an Android TCP/JPEG hub, camera lifecycle/health reporting, timestamp-skew validation, ArUco detection for both 4x4 headset and 6x6 room-marker dictionaries, chessboard intrinsics, marker-based room extrinsics, optional YOLO 2D pose detection, calibrated 3D triangulation/fusion, and a native tracking provider. VRChat OSC position output is implemented behind the freshness gate. ESP32 streaming, temporal skeleton solving, avatar IK, and full live-output configuration remain staged engine work; the UI labels these as pending rather than simulating live data.

## Driver4VR integration status
The Driver4VR adapter detects the installation, reports process status, and supports opt-in launch management. VECTRA does not yet ingest Driver4VR poses; a supported pose-data transport must be verified before claiming live hybrid fusion. See [docs/DRIVER4VR_INTEGRATION.md](docs/DRIVER4VR_INTEGRATION.md).

## Core validity invariant
A detector returning keypoints does not make a pose safe to publish. Live output requires valid room calibration, synchronized observations, a non-empty 3D pose, and positive quality. The output gate enforces this at the adapter boundary.

## Roadmap
- [x] Clean package layout and typed core contracts
- [x] Calibration-aware live-output safety gate
- [x] Unit-test and CI foundation
- [x] Hybrid provider contracts and Driver4VR lifecycle adapter
- [x] Initial desktop studio shell and local camera preview
- [ ] Android/IP camera ingestion and multi-camera synchronization
- [ ] Intrinsic/extrinsic room calibration solver
- [ ] Native 2D body/marker detection and 3D pose fusion
- [ ] Skeleton solving, tracker mapping, and recording
- [ ] VRChat OSC and SteamVR output
- [ ] Verify and implement a supported Driver4VR pose-data bridge
