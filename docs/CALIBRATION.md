# Camera calibration workflow

The calibration code is implemented as reusable Python services. The desktop
now includes a guided chessboard intrinsics capture page with per-camera sample
collection and persisted intrinsic drafts. Room-marker placement and guided
extrinsics capture are still being built.

## 1. Camera intrinsics

VECTRA currently provides `ChessboardCalibrator`.

Default pattern:
- 9 inner corners across
- 6 inner corners down
- 24 mm square size
- at least 8 accepted views

Print a checkerboard with the matching inner-corner dimensions and measure the
actual square size. Capture views at different distances, tilts, and image
positions. Avoid using eight nearly identical frames.

Example:

```python
from vectra.calibration import ChessboardCalibrator

calibrator = ChessboardCalibrator(
    "opencv:0",
    columns=9,
    rows=6,
    square_size_m=0.024,
)

# For each camera frame:
if calibrator.add_frame(frame.image):
    print("Accepted calibration view:", calibrator.sample_count)

intrinsics = calibrator.calibrate(image_width=1280, image_height=720)
```

The result contains the camera matrix, distortion coefficients, image size,
and RMS reprojection error.

## 2. Room marker coordinates

Use one consistent room coordinate system measured in meters. The example
layout at `config/room_markers.example.json` uses +X right, +Y up, and +Z
forward, with one 6x6 marker per wall. It is a template: adjust room dimensions,
marker positions, and IDs to match your physical setup. Every room marker definition must specify:
- the OpenCV dictionary name,
- marker ID,
- the four marker corner coordinates in world space.

Corner order must match the detected ArUco order: top-left, top-right,
bottom-right, bottom-left as viewed by the camera. The marker's printed
orientation on each wall must match the corresponding corner coordinates. Keep
each marker flat and measure its physical placement carefully.

VECTRA supports separate dictionaries in the same frame. A common arrangement
is a 4x4 dictionary for the headset reference marker and 6x6 markers for fixed
room references. Each marker is identified by the pair
`(dictionary_name, marker_id)`, so IDs can overlap across dictionaries.

Example definition for one square marker lying in the room's XY plane:

```python
from vectra.calibration import RoomMarkerDefinition

wall_marker = RoomMarkerDefinition(
    dictionary_name="DICT_6X6_250",
    marker_id=10,
    corners_world_m=(
        (-1.0, 2.2, 0.0),
        (-0.8, 2.2, 0.0),
        (-0.8, 2.0, 0.0),
        (-1.0, 2.0, 0.0),
    ),
)
```

The example coordinates are illustrative only. Enter measured positions for
your actual room and marker orientation.

## 3. Camera-to-room extrinsics

For each camera:
1. Load its intrinsic calibration.
2. Detect the known room markers in a frame.
3. Match observations to their room marker definitions.
4. Run `estimate_camera_extrinsics`.
5. Inspect reprojection error and confirm the solved camera position.

A camera needs at least one fully observed, known marker. More markers and
well-distributed image observations improve stability.

## 4. Save a calibration profile

A profile stores the intrinsics, extrinsics, marker definitions, world-frame
name, and creation timestamp:

```python
from vectra.calibration import CalibrationProfile, CalibrationStore

profile = CalibrationProfile(
    profile_id="room-main",
    world_frame="room-origin",
    camera_intrinsics={"opencv:0": intrinsics_left, "opencv:1": intrinsics_right},
    camera_extrinsics={"opencv:0": extrinsics_left, "opencv:1": extrinsics_right},
    marker_definitions=(wall_marker,),
    created_at_ns=timestamp_ns,
)

store = CalibrationStore("config/calibrations")
store.save(profile)
loaded = store.load("room-main")
assert loaded.is_valid
```

A profile is considered valid when at least two cameras have both intrinsics
and extrinsics and their reprojection errors are within the current 5 px
profile threshold. The runtime fusion stage also applies its own stricter
reprojection check.

## Current limitation

The solvers, models, detector, and profile storage are implemented. The
desktop capture wizard, marker placement editor, calibration quality overlay,
and automatic multi-camera calibration session are not yet connected to these
services. Until then, the calibration page explicitly keeps live output locked.
