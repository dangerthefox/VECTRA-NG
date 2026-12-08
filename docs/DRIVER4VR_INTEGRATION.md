# Driver4VR integration

## Integration boundary

VECTRA-NG treats Driver4VR as an external tracking application behind the
common `TrackingProvider` contract. The first integration milestone covers:

- executable discovery (configured path, PATH, and common Windows install paths),
- installed/running status,
- opt-in process launch,
- stopping only a Driver4VR process launched by VECTRA,
- provider lifecycle and status reporting.

## Explicit limitation

This adapter does **not** currently ingest Driver4VR body poses. No public,
supported pose-data transport has been verified in this project. Therefore
`pose_feed_connected` remains false and `latest_pose()` returns `None`.

Do not infer an integration API from Driver4VR's ability to publish trackers to
SteamVR or VRChat. Before implementing a data bridge, verify a supported SDK,
IPC/API, documented network protocol, or another authorized interface. Record
the protocol, version compatibility, coordinate conventions, timestamps, and
tracker semantics in this document.

## Ownership and safety

- `auto_launch` defaults to false; users must opt in to launching Driver4VR.
- VECTRA terminates only a process it launched itself.
- A manually launched Driver4VR instance is observed but not terminated.
- The tracking manager allows one selected provider at a time to avoid duplicate
  tracker publishing.
- Switching stops the current provider first. If the requested provider fails
  to start, the manager attempts to restore the previous provider.
- Live VECTRA output must continue to pass through `LiveOutputGate`.

## Future hybrid fusion

True simultaneous fusion requires a verified Driver4VR pose feed. Until then,
Driver4VR and VECTRA Native are alternative providers, not simultaneous inputs
to a fusion algorithm. Once a bridge exists, convert external poses into
VECTRA's canonical coordinate frame and timestamp model before fusion.
