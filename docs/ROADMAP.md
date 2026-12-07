# Roadmap

## Phase 0 — Foundation
- [x] Package layout, CI, core models, interfaces, output safety gate
- [x] Hybrid provider registry, exclusive switching, and rollback
- [x] Draft desktop studio shell and launch commands

## Phase 1 — Camera acquisition and provider engine
- [x] Common tracking-provider contract and capability model
- [x] Driver4VR executable discovery and opt-in process lifecycle
- [x] OpenCV local camera discovery and capture source
- [x] Camera manager with lifecycle, health, and frame-rate reporting
- [x] Timestamp-based multi-camera skew validation
- [x] Native tracking engine worker and provider adapter
- [x] Android phone TCP/JPEG camera source and disconnect handling
- [ ] ESP32 camera stream source and device discovery
- [ ] Buffered per-camera capture workers for tighter synchronization
- [ ] Verify a supported Driver4VR pose-data transport and implement ingestion

## Phase 2 — Calibration
- [x] Configurable ArUco detection for 4x4 headset and 6x6 room dictionaries
- [x] Chessboard intrinsic calibration solver
- [x] Marker-based camera-to-room extrinsics solver
- [x] Versioned JSON calibration profile storage
- [ ] Calibration capture wizard and quality visualization in the desktop UI
- [ ] Multi-marker room board setup and calibration validation

## Phase 3 — Tracking and fusion
- [x] Optional YOLO 2D human pose adapter
- [x] Calibrated two-view 3D triangulation with reprojection checks
- [x] Confidence-aware multi-camera pose fusion
- [x] Subject selection guard when multiple people are visible
- [x] Timestamp freshness and future-skew checks at live-output boundary
- [x] Time-aware exponential joint smoothing and basic segment-orientation estimates
- [ ] Anatomical joint limits, avatar proportions, and outlier rejection
- [ ] Occlusion handling and cross-camera subject association

## Phase 4 — Avatar and outputs
- [ ] Skeleton definition, joint limits, and avatar proportions
- [ ] IK, floor alignment, and tracker placement
- [x] VRChat OSC tracker position adapter and gated publisher
- [ ] SteamVR tracker driver and runtime integration
- [ ] Resonite and SlimeVR adapters

## Phase 5 — Studio workflow
- [x] Qt studio with Dashboard, multi-camera preview, Calibration, Tracking, Trackers, Providers, Output, and Settings pages
- [x] Live provider state, native/Driver4VR controls, calibration profile import, model-path settings, and VRChat OSC controls
- [ ] Recording and playback
- [ ] Export formats
- [ ] Windows packaging, installer, and release automation
