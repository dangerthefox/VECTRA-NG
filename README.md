# VECTRA-NG

**A modular, multi-camera motion-capture studio for real-time 3D tracking and VR integration.**

VECTRA-NG is a clean-slate successor to VECTRA. It separates camera acquisition, synchronization, calibration, pose estimation, multi-camera fusion, skeletal solving, recording, and output adapters into independently testable subsystems.

> Foundation release: this commit establishes the architecture and developer workflow. Hardware capture, calibrated reconstruction, and VR output will arrive in staged milestones.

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
  ui/           Desktop user interface
```

### Driver4VR integration status

The first Driver4VR milestone detects the installation, reports process status,
and supports opt-in launch management. VECTRA does not yet ingest Driver4VR
poses; a supported pose-data transport must be verified before claiming live
hybrid fusion. See [docs/DRIVER4VR_INTEGRATION.md](docs/DRIVER4VR_INTEGRATION.md).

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
- [x] Hybrid provider contracts, registry, manager, and Driver4VR lifecycle adapter
- [ ] Verify and implement a supported Driver4VR pose-data bridge
- [ ] Native multi-camera capture, calibration, and tracking
- [ ] VRChat OSC, SteamVR output, recording, and full studio UI

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/DRIVER4VR_INTEGRATION.md](docs/DRIVER4VR_INTEGRATION.md).
