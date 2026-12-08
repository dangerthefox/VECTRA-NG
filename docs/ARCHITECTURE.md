# Architecture

## Provider architecture

VECTRA-NG has a provider boundary so external tracking applications and the
native VECTRA engine can be selected through one lifecycle contract.

```text
                 VECTRA-NG application
                          |
                 ProviderRegistry
                          |
                  TrackingManager
                    /         \
                   /           \
        VECTRA Native         Driver4VR
        (camera engine)   (external app adapter)
                   \           /
                    \         /
                canonical Pose3D contract
                          |
             calibration / fusion / skeleton
                          |
                  LiveOutputGate
                          |
                    output adapters
```

The Driver4VR adapter provides executable discovery, status, and opt-in
process lifecycle management. It does not yet ingest Driver4VR poses.
Until a supported pose transport is verified and implemented, Driver4VR and
VECTRA Native are selectable alternatives, not simultaneous fusion inputs.
The tracking manager permits one active provider at a time to avoid duplicate
tracker publishing.

## Native camera pipeline

```text
USB / IP / Android camera sources
   ↓ timestamped CameraFrame
CameraManager
   ↓ per-camera latest frames
FrameSynchronizer
   ↓ synchronized camera set
ArUco marker detector + 2D body pose detector
   ↓ per-camera image observations
Intrinsics + known room-marker coordinates
   ↓ camera-to-room extrinsics
Multi-view triangulation + reprojection validation
   ↓ fused Pose3D
Headset 4x4 marker pose estimation + multi-camera head fusion
Time-aware joint smoothing + tracker anchor/orientation estimates
   ↓ validated body pose
Anatomical constraints / avatar IK (next stage)
Recording ─────────────── Output adapters
```

The current native foundation includes OpenCV local-camera capture,
timestamp-skew validation, ArUco 4x4/6x6 detection, chessboard intrinsics,
marker-based extrinsics, optional YOLO pose detection, triangulation, and
confidence-aware fusion. Android/IP sources, temporal tracking, skeleton
solving, and live output adapters remain future milestones.

## Live-output validity invariant

A pose is not publishable merely because a detector returned keypoints. Live
output requires:
- valid room calibration,
- synchronized observations,
- a non-empty 3D pose,
- positive pose quality,
- a recent monotonic timestamp (250 ms maximum age by default),
- no timestamp more than 50 ms into the future.

The `LiveOutputGate` enforces these checks at the adapter boundary. The UI
must explain why output is locked.

## Module boundaries
- `cameras`: camera lifecycle and timestamped frame delivery
- `calibration`: intrinsics, camera-to-room transforms, calibration quality, persistence
- `tracking`: 2D detection, correspondence, triangulation, fusion, and provider loop
- `providers`: tracking-engine contracts, registration, selection, and external adapters
- `skeleton`: anatomical model, constraints, IK, filtering
- `recording`: durable takes and deterministic playback
- `outputs`: protocol-specific integrations; never bypass the output gate
- `ui`: observes application state and issues commands, not tracking algorithms
