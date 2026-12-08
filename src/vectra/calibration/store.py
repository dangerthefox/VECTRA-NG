from __future__ import annotations

import json
from pathlib import Path

from vectra.calibration.models import (
    CalibrationError,
    CalibrationProfile,
    CameraExtrinsics,
    CameraIntrinsics,
    RoomMarkerDefinition,
)


class CalibrationStore:
    """JSON-backed storage for named, versioned room calibration profiles."""

    FORMAT_VERSION = 1

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def save(self, profile: CalibrationProfile) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        destination = self._profile_path(profile.profile_id)
        payload = {
            "format_version": self.FORMAT_VERSION,
            "profile_id": profile.profile_id,
            "world_frame": profile.world_frame,
            "created_at_ns": profile.created_at_ns,
            "camera_intrinsics": {
                camera_id: {
                    "camera_id": item.camera_id,
                    "image_width": item.image_width,
                    "image_height": item.image_height,
                    "camera_matrix": list(item.camera_matrix),
                    "distortion_coefficients": list(item.distortion_coefficients),
                    "reprojection_error_px": item.reprojection_error_px,
                }
                for camera_id, item in profile.camera_intrinsics.items()
            },
            "camera_extrinsics": {
                camera_id: {
                    "camera_id": item.camera_id,
                    "world_to_camera_rotation": list(item.world_to_camera_rotation),
                    "world_to_camera_translation_m": list(
                        item.world_to_camera_translation_m
                    ),
                    "camera_position_world_m": list(item.camera_position_world_m),
                    "reprojection_error_px": item.reprojection_error_px,
                    "marker_ids": list(item.marker_ids),
                }
                for camera_id, item in profile.camera_extrinsics.items()
            },
            "marker_definitions": [
                {
                    "dictionary_name": marker.dictionary_name,
                    "marker_id": marker.marker_id,
                    "corners_world_m": [list(point) for point in marker.corners_world_m],
                }
                for marker in profile.marker_definitions
            ],
        }
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
        return destination

    def load(self, profile_id: str) -> CalibrationProfile:
        source = self._profile_path(profile_id)
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise
        except (OSError, json.JSONDecodeError) as exc:
            raise CalibrationError(f"Could not read calibration profile '{profile_id}'.") from exc
        if payload.get("format_version") != self.FORMAT_VERSION:
            raise CalibrationError("Unsupported calibration profile format version.")
        try:
            intrinsics = {
                camera_id: CameraIntrinsics(
                    camera_id=item["camera_id"],
                    image_width=int(item["image_width"]),
                    image_height=int(item["image_height"]),
                    camera_matrix=tuple(float(value) for value in item["camera_matrix"]),
                    distortion_coefficients=tuple(
                        float(value) for value in item["distortion_coefficients"]
                    ),
                    reprojection_error_px=float(item["reprojection_error_px"]),
                )
                for camera_id, item in payload["camera_intrinsics"].items()
            }
            extrinsics = {
                camera_id: CameraExtrinsics(
                    camera_id=item["camera_id"],
                    world_to_camera_rotation=tuple(
                        float(value) for value in item["world_to_camera_rotation"]
                    ),
                    world_to_camera_translation_m=(
                        float(item["world_to_camera_translation_m"][0]),
                        float(item["world_to_camera_translation_m"][1]),
                        float(item["world_to_camera_translation_m"][2]),
                    ),
                    camera_position_world_m=(
                        float(item["camera_position_world_m"][0]),
                        float(item["camera_position_world_m"][1]),
                        float(item["camera_position_world_m"][2]),
                    ),
                    reprojection_error_px=float(item["reprojection_error_px"]),
                    marker_ids=tuple(int(value) for value in item["marker_ids"]),
                )
                for camera_id, item in payload["camera_extrinsics"].items()
            }
            markers = tuple(
                RoomMarkerDefinition(
                    dictionary_name=item["dictionary_name"],
                    marker_id=int(item["marker_id"]),
                    corners_world_m=tuple(
                        (
                            float(point[0]),
                            float(point[1]),
                            float(point[2]),
                        )
                        for point in item["corners_world_m"]
                    ),
                )
                for item in payload["marker_definitions"]
            )
            return CalibrationProfile(
                profile_id=str(payload["profile_id"]),
                world_frame=str(payload["world_frame"]),
                camera_intrinsics=intrinsics,
                camera_extrinsics=extrinsics,
                marker_definitions=markers,
                created_at_ns=int(payload["created_at_ns"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, CalibrationError):
                raise
            raise CalibrationError(
                f"Calibration profile '{profile_id}' contains invalid data."
            ) from exc

    def list_profiles(self) -> tuple[str, ...]:
        if not self.root.exists():
            return ()
        return tuple(sorted(path.stem for path in self.root.glob("*.json")))

    def delete(self, profile_id: str) -> None:
        self._profile_path(profile_id).unlink(missing_ok=True)

    def _profile_path(self, profile_id: str) -> Path:
        if not profile_id or any(
            character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for character in profile_id
        ):
            raise CalibrationError("Invalid calibration profile ID.")
        return self.root / f"{profile_id}.json"
