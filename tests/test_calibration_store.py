from __future__ import annotations

import json

import pytest

from vectra.calibration.models import (
    CalibrationError,
    CalibrationProfile,
    CameraExtrinsics,
    CameraIntrinsics,
    RoomMarkerDefinition,
)
from vectra.calibration.store import CalibrationStore


def profile() -> CalibrationProfile:
    intrinsics = {
        camera_id: CameraIntrinsics(
            camera_id=camera_id,
            image_width=640,
            image_height=480,
            camera_matrix=(500.0, 0.0, 320.0, 0.0, 500.0, 240.0, 0.0, 0.0, 1.0),
            distortion_coefficients=(0.0, 0.0, 0.0, 0.0, 0.0),
            reprojection_error_px=0.3,
        )
        for camera_id in ("cam-a", "cam-b")
    }
    extrinsics = {
        camera_id: CameraExtrinsics(
            camera_id=camera_id,
            world_to_camera_rotation=(
                1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0
            ),
            world_to_camera_translation_m=(0.0, 0.0, 0.0),
            camera_position_world_m=(0.0, 0.0, 0.0),
            reprojection_error_px=0.4,
            marker_ids=(1, 2),
        )
        for camera_id in ("cam-a", "cam-b")
    }
    marker = RoomMarkerDefinition(
        "DICT_6X6_250",
        1,
        (
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (1.0, 1.0, 0.0),
            (0.0, 1.0, 0.0),
        ),
    )
    return CalibrationProfile(
        profile_id="living-room",
        world_frame="room-origin",
        camera_intrinsics=intrinsics,
        camera_extrinsics=extrinsics,
        marker_definitions=(marker,),
        created_at_ns=123456789,
    )


def test_calibration_profile_is_valid_with_two_calibrated_cameras() -> None:
    item = profile()
    assert item.is_valid
    assert item.calibrated_camera_ids == ("cam-a", "cam-b")


def test_calibration_store_round_trips_profiles(tmp_path: object) -> None:
    store = CalibrationStore(tmp_path)  # type: ignore[arg-type]
    original = profile()

    saved_path = store.save(original)
    loaded = store.load("living-room")

    assert saved_path.exists()
    assert loaded == original
    assert store.list_profiles() == ("living-room",)


def test_calibration_store_rejects_path_traversal(tmp_path: object) -> None:
    store = CalibrationStore(tmp_path)  # type: ignore[arg-type]
    with pytest.raises(CalibrationError, match="Invalid calibration profile ID"):
        store.load("../outside")


def test_calibration_store_rejects_unknown_format_version(tmp_path: object) -> None:
    store = CalibrationStore(tmp_path)  # type: ignore[arg-type]
    store.root.mkdir(parents=True)
    (store.root / "broken.json").write_text(
        json.dumps({"format_version": 99}), encoding="utf-8"
    )

    with pytest.raises(CalibrationError, match="Unsupported"):
        store.load("broken")


def test_calibration_profile_requires_safe_profile_id() -> None:
    item = profile()
    with pytest.raises(CalibrationError, match="Profile ID"):
        CalibrationProfile(
            profile_id="../bad",
            world_frame=item.world_frame,
            camera_intrinsics=item.camera_intrinsics,
            camera_extrinsics=item.camera_extrinsics,
            marker_definitions=item.marker_definitions,
            created_at_ns=item.created_at_ns,
        )
