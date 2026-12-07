# VECTRA-NG Architecture

## Product architecture decision

VECTRA-NG follows an **expanded Driver4VR-inspired studio** direction with **camera tracking as the only first-class tracking input** for the initial product. The workflow should feel direct: connect cameras, verify previews, calibrate the room, configure tracking, inspect the body solve, then enable VR output. The implementation remains modular and testable rather than copying another application's internals or UI.

### Supported camera classes

- USB cameras and webcams
- Network/IP cameras using supported stream transports
- Android phones acting as network cameras, with device identity and telemetry
- Multiple simultaneous cameras (two-camera minimum for initial stereo reconstruction; additional cameras improve coverage and robustness)

A camera source implements one common lifecycle and frame contract regardless of transport. Transport-specific code must not leak into calibration, tracking, or UI modules.

### Explicitly deferred

IMU-only tracking, native SlimeVR tracker hardware, SteamVR driver development, and generic external tracker ingestion are not part of the camera-first implementation. Future support must enter through separately designed adapters and must not weaken the camera pipeline's contracts.

## Studio workspaces

| Workspace | Responsibility |
|---|---|
| Dashboard | Readiness summary, connected cameras, health, calibration state, tracking quality, output lock reason |
| Devices | Discovery, pairing, device identity, reconnects, telemetry, diagnostics |
| Cameras | Source configuration, live preview, resolution/FPS/exposure, per-camera health |
| Calibration | Intrinsics, shared-marker extrinsics, room origin, floor plane, quality and profile management |
| Tracking | Detector configuration, 2D observations, 3D reconstruction, fused skeleton, confidence and latency |
| VR Integration | VRChat OSC endpoint, joint mapping, output preview, safe start/stop |
| Recording | Session capture, timeline, playback, export |
| Settings | Performance profiles, network, paths, diagnostics, preferences |

The dashboard is the default landing page. Workspaces are views over application services and state; they must not implement vision, calibration, fusion, or output logic themselves.

## Layered subsystem layout

```text
src/vectra/
  app/          Application startup, dependency composition, commands
  core/         Domain models, events, state, service interfaces, validity rules
  devices/      Discovery, registry, pairing, health, reconnect policy
  cameras/      USB/IP/Android camera sources and frame transport
  sync/         Clock alignment, frame grouping, freshness and skew checks
  calibration/  Intrinsics, extrinsics, room coordinates, floor plane, profiles
  vision/       Marker detection and pluggable 2D pose detectors
  tracking/     Correspondence, triangulation, fusion, temporal filtering
  skeleton/     Body model, joint constraints, IK, floor alignment
  outputs/      VRChat OSC and future output adapters
  recording/    Session schema, capture, playback, export
  ui/           Dashboard and workspace presentation
```

Keep domain contracts in `core` small and typed. Optional hardware/AI libraries must be imported at subsystem boundaries so core package imports and unit tests work without camera hardware, Qt, or GPU support.

## Runtime data flow

```text
Camera discovery / device registry
              ↓
USB, IP, and Android camera source adapters
              ↓ timestamped frames + device telemetry
Clock alignment and synchronized frame grouping
              ↓ synchronized multi-camera set
Marker observations + per-camera 2D body pose
              ↓ calibrated observations
Multi-view correspondence and triangulation
              ↓ candidate 3D joints
Confidence-weighted fusion and temporal filtering
              ↓ fused 3D body pose
Skeleton constraints, IK, floor alignment
              ↓ validated body pose
          Recording service
              ↓
       Output safety gate
              ↓
       VRChat OSC adapter
```

Recording should be able to capture source metadata, timestamps, calibration/profile identifiers, observations, and solved poses. Playback should feed the same downstream processing interfaces where practical, enabling deterministic debugging without connected cameras.

## Core contracts

### Camera source
A source exposes a stable device ID, capabilities, connection state, start/stop lifecycle, timestamped frames, and health telemetry. Frames include source timestamp, dimensions, pixel format/encoding, and payload or image buffer. Slow or disconnected sources must not block other camera readers.

### Synchronization
Use monotonic timestamps and track clock offset/uncertainty per source. Group frames within a configurable synchronization tolerance; expose skew, missing-frame, and stale-frame metrics. Never silently pretend unsynchronized frames are simultaneous.

### Calibration
Separate camera intrinsics from camera-to-room extrinsics. A room profile records coordinate convention, units, marker-board definition, camera identities, calibration version, floor plane, and quality metrics. Calibration must be invalidated or marked stale when relevant camera geometry or identity changes.

### Vision and tracking
Pose detectors are pluggable and return normalized per-camera observations with confidence and timestamps. Marker detection is a separate observation provider. Triangulation consumes calibrated multi-view correspondences; fusion reports per-joint confidence and provenance. Detector output alone is never considered a 3D body pose.

### Skeleton
The skeleton layer converts fused 3D joints into a stable body model, applies joint limits and constraints, solves IK, and estimates floor alignment. Filtering must expose latency and confidence trade-offs rather than hiding them.

### Output adapters
Output adapters consume only validated body-pose snapshots. VRChat OSC is the first target. Adapter-specific mapping and transport are isolated from tracking and UI. The UI may request output start/stop, but the output gate makes the final publish decision.

## Live-output validity invariant

Live output is locked unless all required conditions are true:

- Room calibration is valid and current for the active cameras.
- Enough cameras contribute usable observations for the configured body solve.
- Observations are synchronized within the configured skew tolerance and are fresh.
- A non-empty 3D pose has been reconstructed.
- Pose quality meets configured minimum thresholds.
- The output mapping and destination are valid.

The `LiveOutputGate` enforces this invariant at the adapter boundary. It returns structured lock reasons for the Dashboard and VR Integration workspace. Loss of any required condition immediately suspends publishing; the system must never keep sending stale body coordinates as if they were live.

## Performance and resilience

- Design for CPU operation; GPU acceleration is optional and capability-detected, never assumed to mean CUDA.
- Allow detector backends and input resolutions to be selected independently.
- Bound frame queues and prefer dropping stale frames over accumulating latency.
- Isolate camera reader failures so one camera can reconnect without taking down the session.
- Expose per-camera FPS, frame age, dropped frames, network latency, synchronization skew, detector time, fusion time, and end-to-end latency.
- Keep preview rendering from back-pressuring frame ingestion or pose processing.

## Testing strategy

- Core contracts, synchronization, calibration math, triangulation, fusion, and output gating: hardware-free unit tests.
- Camera transports: protocol and mocked-source tests plus optional hardware integration tests.
- Vision: recorded sample frames and deterministic fixtures; no mandatory GPU in CI.
- UI: state-to-view tests and command wiring tests; no algorithms embedded in widgets.
- End-to-end: recorded multi-camera sessions replayed through calibration, tracking, skeleton, and output simulation.
