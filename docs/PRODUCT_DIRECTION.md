# VECTRA-NG Product Direction

## Product definition

VECTRA-NG is an expanded, Driver4VR-inspired desktop full-body tracking studio.
It should feel like a complete operator application: connect cameras, verify
their health, calibrate the room, inspect a live body solve, assign trackers,
and connect to VRChat/SteamVR from one coherent workspace.

This is an original implementation and visual identity. Driver4VR is a workflow
reference, not a source of copied code, assets, branding, or proprietary behavior.

## Scope decision

**Tracking input: camera-based only.**

In scope:
- Android phones used as wireless cameras (initial priority).
- USB webcams and supported IP/RTSP cameras.
- Two-camera minimum for initial 3D triangulation; scale to three or more cameras.
- ArUco markers for camera-to-room calibration and headset/reference alignment.
- 2D body landmark detection, multi-view correspondence, triangulation, fusion,
  skeleton constraints, temporal filtering, and confidence/health reporting.
- Virtual tracker generation and VRChat/SteamVR output after calibration is valid.

Out of scope for the initial product:
- IMU body trackers, wearable inertial sensors, SlimeVR hardware input.
- Kinect/depth-camera-specific pipelines.
- Hand/finger tracking as a launch requirement.
- Wireless tracker hardware protocols unrelated to camera acquisition.

The architecture should keep source interfaces extensible, but the product plan
must not spend milestone time implementing IMU or non-camera tracking.

## Core user workflow

1. **Launch** — open the studio and see system readiness at a glance.
2. **Connect devices** — add Android, USB, or network cameras; name and arrange them.
3. **Verify cameras** — preview each feed, monitor FPS, latency, dropped frames,
   resolution, connection state, and device identity.
4. **Calibrate cameras** — run intrinsics calibration, then shared-marker room
   calibration; show reprojection error and camera placement/coverage.
5. **Calibrate body** — guide the user through a neutral reference pose, floor
   alignment, height/scale, and tracker assignment.
6. **Track** — show a live 3D skeleton, per-joint confidence, camera contribution,
   occlusion warnings, and tracking quality.
7. **Connect VR** — expose calibrated virtual trackers to SteamVR and send
   supported VRChat OSC tracking data.
8. **Record** — capture synchronized camera/pose streams, replay, and diagnose.

## Desktop information architecture

Primary navigation:
- **Home** — readiness, connected devices, calibration state, quick actions.
- **Devices** — device discovery, camera naming, network details, health.
- **Cameras** — multi-camera live preview, per-camera settings, sync diagnostics.
- **Calibration** — camera intrinsics, room geometry, floor, body calibration.
- **Tracking** — 3D avatar/skeleton viewport, joint confidence, solver settings.
- **Trackers** — body-point mapping, virtual tracker status, recentering.
- **VR** — SteamVR runtime, VRChat OSC endpoint, connection and output safety.
- **Studio** — recording, playback, export, session diagnostics.
- **Settings** — performance, models, network, UI, logs.

The main studio window should prioritize a large 3D tracking viewport, with
dockable camera previews and device/health panels. A guided setup mode should
coexist with an advanced mode for detailed tuning.

## Runtime architecture

Keep the data plane independent from the Qt UI. The UI sends commands and
subscribes to immutable snapshots/events; it must not run camera reads,
inference, triangulation, or network loops on the UI thread.

```text
Camera Providers
  Android TCP | USB/OpenCV | IP/RTSP
          |
          v
Frame Ingress + Device Registry
          |
          v
Timestamp Normalization + Synchronizer
          |
          v
Camera Calibration + ArUco Observations
          |
          v
2D Pose Detection (pluggable provider)
          |
          v
Multi-view Association + Triangulation
          |
          v
Confidence Fusion + Temporal Filter
          |
          v
Human Skeleton + Constraints / IK
          |
          +------> Recording / Playback
          |
          v
Tracker Mapping + Calibration
          |
          v
Live Output Gate
          |
          +------> SteamVR virtual tracker driver
          +------> VRChat OSC adapter

Qt Desktop UI <---- application service/events/snapshots ----> Runtime
```

## Required subsystem boundaries

- `app`: application composition, lifecycle, commands, session orchestration.
- `core`: typed data models, events, clocks, health, configuration, safety rules.
- `cameras`: provider interfaces, Android receiver, USB/IP capture, frame queues.
- `sync`: clock offset estimation, timestamp normalization, frame grouping.
- `calibration`: camera intrinsics, ArUco detection, extrinsics, room/floor model,
  calibration persistence and quality.
- `detection`: 2D body landmark detector interface and model providers.
- `tracking`: multi-view association, triangulation, fusion, temporal tracking.
- `skeleton`: canonical skeleton, joint constraints, IK, body proportions.
- `trackers`: body-point mapping, virtual tracker state, recentering.
- `outputs`: SteamVR driver and VRChat OSC; every live output passes the gate.
- `recording`: synchronized raw/derived session data, replay, export.
- `ui`: Qt views, view models/controllers, setup wizard, diagnostics.

## Non-negotiable correctness and safety rules

- No live tracker output before room and body calibration are valid.
- No output from stale, unsynchronized, low-confidence, or incomplete poses.
- Missing cameras and occlusion must degrade gracefully, not fabricate certainty.
- Device timestamps must be mapped to a shared monotonic timeline before fusion.
- Raw capture timestamps and source metadata must remain available for debugging.
- Camera processing and inference must be asynchronous and bounded to control latency.
- The operator must be able to see exactly why tracking/output is degraded or locked.
- Camera-only tracking remains the supported product scope until explicitly changed.

## Hardware and performance approach

- Windows is the primary desktop target; Linux remains supported for development.
- Camera capture and CPU-only core operation must work without a dedicated GPU.
- AI inference providers are optional and selectable; do not hard-require CUDA.
- The Radeon RX Vega M GL is not assumed to support modern CUDA workloads.
  Prefer CPU/DirectML/ONNX-compatible paths where practical, and benchmark before
  selecting an inference backend as the default.
- Support 2–3 cameras as the first real multi-camera target; design for more.
- Expose per-stage latency and queue depth so performance tuning is evidence-based.

## Acceptance criteria for a usable first release

- Two Android cameras can stream concurrently into the Windows studio.
- Two USB cameras can be selected and previewed through the same provider contract.
- Device loss/reconnect is visible and does not crash the application.
- Room calibration can be completed and saved, then restored on restart.
- Two or more calibrated cameras produce a stable 3D body skeleton.
- A guided body calibration maps the skeleton to the canonical avatar.
- Tracker output remains locked until all required validity checks pass.
- VRChat/SteamVR output can be enabled, disabled, and recentered from the UI.
- Recording and playback reproduce the same derived tracking session.

## Delivery principle

Build vertical slices that are testable end to end. Do not spend weeks building a
large UI around placeholder algorithms. Each milestone should deliver a working
path from physical cameras to a visible, diagnosable result.
