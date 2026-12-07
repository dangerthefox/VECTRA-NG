# Architecture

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
- `skeleton`: anatomical model, constraints, IK, filtering
- `recording`: durable takes and deterministic playback
- `outputs`: protocol-specific integrations; never bypass the output gate
- `ui`: observes application state and issues commands, not tracking algorithms
