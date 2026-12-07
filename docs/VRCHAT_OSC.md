# VRChat OSC output

VECTRA-NG sends OSC tracker data to VRChat's default local OSC receiver at
`127.0.0.1:9000`. The adapter implements the documented tracker endpoints:

- Tracker IDs 1–8: hip, chest, left/right feet, left/right knees, left/right
  upper arms (VRChat maps elbow trackers to elbows and shoulders)
- Optional head alignment: `/tracking/trackers/head/position` and
  `/tracking/trackers/head/rotation`

Each message carries three floats. VRChat expects world-space positions in
meters and Euler rotations in degrees, using a left-handed Unity coordinate
system with +Y up. See the
[official VRChat OSC Trackers documentation](https://docs.vrchat.com/docs/osc-trackers).

## Coordinate alignment

Use `TrackingSpaceTransform` to align the calibrated room origin, yaw, and
scale to VRChat's tracking space:

```python
from vectra.core.models import Vec3
from vectra.outputs import TrackingSpaceTransform, VRChatOSCOutput

transform = TrackingSpaceTransform(
    origin=Vec3(1.2, 0.0, -0.4),
    yaw_degrees=90.0,
    scale=1.0,
)
output = VRChatOSCOutput(
    host="127.0.0.1",
    port=9000,
    transform=transform,
    enabled_tracker_ids=(1, 3, 4),
)
```

The example transform values are illustrative. Calibrate the room axes and
origin before enabling live output. You can choose a conservative subset of
tracker IDs; sending fewer high-quality points may produce better IK than
sending every uncertain joint.

Head position and rotation are optional alignment references. The native
pipeline can estimate head position and Euler orientation from the configured
headset ArUco marker after room calibration. Configure its dictionary, ID, and
physical size in Settings; the default is DICT_4X4_50, marker ID 0, and 100 mm. The native
postprocessor derives basic segment orientations for hip, chest, upper-arm,
knee, and ankle trackers. These are useful initial estimates, not a complete
six-degree-of-freedom anatomical solver.

## Safety

Always publish through `LiveOutputGate` or `LiveOutputController`. The gate
blocks uncalibrated, unsynchronized, low-quality, stale, and future-dated
poses. Do not call the OSC adapter directly from detector callbacks.
