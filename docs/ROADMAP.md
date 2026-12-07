# VECTRA-NG Implementation Roadmap

The product target is an expanded, Driver4VR-inspired desktop studio with camera tracking as the first and only in-scope tracking input. Each milestone should leave the application runnable and testable. Keep core functionality hardware-independent where possible.

## Phase 0 — Foundation and product contracts
- [x] Clean package layout, typed core models, interfaces, CI, and output safety gate
- [x] Establish Windows/Linux-first development workflow
- [ ] Finalize coordinate conventions, units, camera frame contract, and body-joint naming
- [ ] Define configuration/profile schema and migration policy

**Exit criteria:** core package imports without optional dependencies; contracts and safety invariants have unit tests.

## Phase 1 — Studio shell and dashboard
- [ ] Build the PySide6 desktop shell with persistent navigation and workspace routing
- [ ] Create Dashboard with device, camera, calibration, tracking, and output status cards
- [ ] Add structured event/state model so UI reflects service state rather than owning it
- [ ] Add diagnostics panel, log viewer, and actionable status/lock explanations
- [ ] Add settings/profile scaffolding and consistent application styling

**Exit criteria:** app launches into a usable dashboard with simulated service state; navigation and diagnostics work before camera hardware is connected.

## Phase 2 — Camera and device connectivity
- [ ] Implement common camera-source interface and device registry
- [ ] Add USB/webcam capture and camera capability enumeration
- [ ] Add IP/network camera sources with bounded buffering and reconnect behavior
- [ ] Integrate Android TCP frame streaming and UDP telemetry protocol
- [ ] Support multiple simultaneous camera sources and per-device configuration
- [ ] Build Devices and Cameras workspaces with previews, FPS, resolution, connection health, and diagnostics

**Exit criteria:** two or more cameras can stream concurrently; disconnect/reconnect of one source does not stop others; stale frames are dropped rather than queued indefinitely.

## Phase 3 — Calibration and room setup
- [ ] Implement camera intrinsic calibration workflow
- [ ] Implement shared-marker extrinsic calibration for camera-to-room transforms
- [ ] Define room coordinate frame, units, origin, and floor plane
- [ ] Add marker-board configuration and printable board generation/documentation
- [ ] Visualize camera positions, coverage, reprojection error, and calibration quality
- [ ] Save, load, version, and invalidate calibration profiles safely

**Exit criteria:** at least two cameras have a repeatable room calibration; quality and failure reasons are visible; calibration survives application restart.

## Phase 4 — Camera-based pose tracking and 3D fusion
- [ ] Add pluggable 2D body-pose detector interface
- [ ] Add CPU-capable baseline detector and optional accelerated backends
- [ ] Add per-camera detection preview and confidence overlays
- [ ] Implement cross-camera correspondence and calibrated triangulation
- [ ] Implement confidence-weighted multi-camera fusion and temporal filtering
- [ ] Expose joint confidence, observation provenance, synchronization skew, and pose freshness
- [ ] Add a 3D tracking workspace with fused skeleton and tracking diagnostics

**Exit criteria:** a recorded or live two-camera session produces a stable, timestamped 3D body pose with measurable confidence and latency.

## Phase 5 — Skeleton solve and VRChat output
- [ ] Define body skeleton, joint naming, coordinate conventions, and joint limits
- [ ] Implement constraints, IK, smoothing, and floor alignment
- [ ] Implement configurable mapping from solved body joints to VRChat OSC trackers
- [ ] Add OSC destination configuration and connection diagnostics
- [ ] Add output preview and explicit start/stop controls
- [ ] Enforce LiveOutputGate lock reasons and immediate suspension on stale/invalid tracking

**Exit criteria:** VRChat output starts only from a calibrated, fresh, synchronized, quality-approved 3D pose and stops safely when validity is lost.

## Phase 6 — Recording, playback, and export
- [ ] Define versioned session format with camera metadata and calibration references
- [ ] Record timestamps, observations, fused poses, and relevant diagnostics
- [ ] Add session browser, timeline, playback, and scrubbing
- [ ] Replay recordings through processing stages for repeatable debugging
- [ ] Add export formats and session integrity checks

**Exit criteria:** a captured session can be reopened, inspected, replayed, and exported without the original cameras connected.

## Phase 7 — Product hardening and release
- [ ] Add performance profiles and CPU/GPU capability detection
- [ ] Add camera/network stress tests and recovery tests
- [ ] Improve onboarding, setup guidance, and contextual diagnostics
- [ ] Add Windows packaging and Linux distribution workflow
- [ ] Add crash reporting/diagnostic bundle export with user consent
- [ ] Document supported camera classes, calibration setup, and troubleshooting

**Exit criteria:** clean install to first camera preview, calibration, tracking simulation, and safe output workflow is documented and repeatable.

## Deferred beyond the camera-first scope
- IMU-only body tracking and wearable inertial trackers
- Native SlimeVR tracker hardware support
- SteamVR driver implementation
- Generic external tracker ingestion

These require separate product and architecture decisions and must not be mixed into the initial camera pipeline.
