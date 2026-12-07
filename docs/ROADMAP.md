# Roadmap

## Phase 0 — Foundation
- [x] Package layout, CI, core models, interfaces, output safety gate
- [ ] Confirm branding and minimum hardware targets

## Phase 1 — Provider foundation and device connectivity
- [x] Common tracking-provider contract and capability model
- [x] Provider registry and exclusive provider manager
- [x] Safe provider switching with rollback on activation failure
- [x] Driver4VR executable discovery and status reporting
- [x] Opt-in Driver4VR launch; only stop processes launched by VECTRA
- [ ] Verify a supported Driver4VR pose-data transport
- [ ] Implement and test Driver4VR pose ingestion
- [ ] Native VECTRA provider implementation
- [ ] OpenCV USB/IP capture implementation
- [ ] Android client protocol and connection diagnostics
- [ ] Device registry, reconnect policy, camera health telemetry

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
