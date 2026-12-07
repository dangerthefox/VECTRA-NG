# Roadmap

## Phase 0 — Foundation
- [x] Package layout, CI, core models, interfaces, output safety gate
- [ ] Confirm branding and minimum hardware targets

## Phase 1 — Device connectivity
- [ ] OpenCV USB/IP capture implementation
- [x] Android frame ingestion and bounded low-latency frame queue
- [x] Android TCP frame protocol, receiver, and connection diagnostics
- [x] Multi-device registry, reconnect handling, and camera health telemetry

## Phase 2 — Calibration
- [ ] Intrinsic calibration workflow
- [ ] Shared-marker extrinsic calibration
- [ ] Room coordinate frame and calibration quality visualization
- [ ] Calibration persistence and versioning

## Phase 3 — Tracking and fusion
- [ ] Pluggable 2D pose detector
- [ ] Multi-view triangulation
- [ ] Confidence-weighted fusion and temporal filtering
- [ ] Freshness and synchronization diagnostics

## Phase 4 — Avatar and outputs
- [ ] Skeleton definition and joint limits
- [ ] IK and floor alignment
- [ ] VRChat OSC adapter
- [ ] Resonite and SlimeVR adapters

## Phase 5 — Studio workflow
- [ ] Recording and playback
- [ ] Export formats
- [ ] Full Qt studio interface
- [ ] Packaging and release automation
