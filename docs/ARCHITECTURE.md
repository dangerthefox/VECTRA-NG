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
        (planned engine)   (external app adapter)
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

The initial Driver4VR adapter provides executable discovery, status, and
opt-in process lifecycle management. It does not yet ingest Driver4VR poses.
Until a supported pose transport is verified and implemented, Driver4VR and
VECTRA Native are selectable alternatives, not simultaneous fusion inputs.
The tracking manager permits one active provider at a time to avoid duplicate
tracker publishing.

## Runtime pipeline

```text
Camera sources
   ↓ timestamped frames
Synchronization / frame grouping
   ↓ synchronized camera set
2D pose estimation + marker observations
   ↓ per-camera observations
Calibration-aware multi-view reconstruction
   ↓ fused 3D pose
Skeleton constraints / IK / filtering
   ↓ validated body pose
Recording ─────────────── Output adapters
```

## Live-output validity invariant

A pose is not publishable merely because a detector returned keypoints. Live output requires:
- valid room calibration,
- synchronized observations,
- a non-empty 3D pose,
- positive pose quality.

The `LiveOutputGate` enforces this invariant at the adapter boundary. The UI must explain why output is locked.

## Module boundaries
- `cameras`: camera lifecycle and timestamped frame delivery
- `calibration`: intrinsics, camera-to-room transforms, calibration quality
- `tracking`: 2D detection, correspondence, triangulation, fusion
- `providers`: tracking-engine contracts, registration, selection, and external adapters
- `skeleton`: anatomical model, constraints, IK, filtering
- `recording`: durable takes and deterministic playback
- `outputs`: protocol-specific integrations; never bypass the output gate
- `ui`: observes application state and issues commands, not tracking algorithms
