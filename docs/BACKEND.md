# Camera Tracking Backend

This document describes the first backend implementation slice. It establishes the service seams used by the future studio UI; it is not yet a production full-body tracker.

## Implemented foundations

- `DeviceRegistry`: registers camera sources, owns open/close lifecycle, provides health snapshots, and isolates per-camera connection failures.
- `FrameSynchronizer`: bounded per-camera frame queues, timestamp-order validation, configurable maximum skew, and synchronized frame groups.
- `PoseDetector` / `PoseObservation`: detector contract for per-camera 2D body observations.
- `PoseReconstructor`: injected contract for calibrated multi-view 3D reconstruction.
- `TrackingEngine`: coordinates synchronization, per-camera detection, and reconstruction without binding the algorithms to a particular AI runtime.
- `CameraTrackingSession`: application service that starts/stops camera sources, ticks the pipeline, exposes status, and routes candidate poses through the output safety gate.

## Current limitations

The detector and reconstructor are interfaces only. A real pose-estimation model, camera intrinsic/extrinsic calibration solver, marker detector, triangulation algorithm, temporal fusion, and VRChat OSC adapter still need implementation. The current synchronizer expects frame timestamps already normalized to one host-monotonic clock domain; Android/network adapters must perform clock-offset estimation before their frames are considered synchronized. The session's initial `tick()` is synchronous and is intended as a simple integration seam, not the final high-throughput worker architecture.

## Intended extension points

1. Implement USB and Android camera source adapters against `CameraSource`.
2. Add a clock-normalization layer and asynchronous bounded frame workers.
3. Implement a CPU baseline detector behind `PoseDetector`, then optional accelerated providers.
4. Implement calibration persistence and a calibrated triangulator behind `PoseReconstructor`.
5. Add a real VRChat OSC output adapter; it must only receive poses accepted by `LiveOutputGate`.
6. Expose session/device/tracking state to the desktop workspaces through application commands and events.

## Safety

No UI component may publish a pose directly. All live outputs must be invoked through the application service and `LiveOutputGate`. A detector result is 2D evidence, not a valid 3D body pose.
