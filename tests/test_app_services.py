from __future__ import annotations

import json
from pathlib import Path

import pytest

from vectra.app.services import AppServiceError, AppServices
from vectra.calibration import CameraExtrinsics, CameraIntrinsics, RoomMarkerDefinition
from vectra.tracking.headset import HeadsetMarkerConfig


def make_services(tmp_path: Path) -> AppServices:
    (tmp_path / "settings.json").write_text(
        json.dumps({"android_port": 0}),
        encoding="utf-8",
    )
    return AppServices(tmp_path)


def test_app_services_start_android_hub_and_register_external_provider(
    tmp_path: Path,
) -> None:
    services = make_services(tmp_path)
    try:
        assert services.android_hub.is_running
        assert services.android_hub.bound_port > 0
        assert "driver4vr" in services.provider_statuses()
    finally:
        services.close()


def test_native_tracking_requires_loaded_calibration_and_cameras(
    tmp_path: Path,
) -> None:
    services = make_services(tmp_path)
    try:
        with pytest.raises(AppServiceError, match="calibration profile"):
            services.start_native_tracking("missing-model.pt")
    finally:
        services.close()


def test_pose_model_path_is_persisted(tmp_path: Path) -> None:
    services = make_services(tmp_path)
    try:
        services.save_pose_model_path("models/yolo-pose.pt")
        settings = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
        assert settings["pose_model_path"] == "models/yolo-pose.pt"
    finally:
        services.close()


def test_invalid_calibration_profile_is_not_activated(tmp_path: Path) -> None:
    services = make_services(tmp_path)
    try:
        with pytest.raises(AppServiceError, match="Could not load calibration"):
            services.load_calibration("../outside")
    finally:
        services.close()

def test_marker_layout_and_camera_drafts_build_persistent_room_profile(
    tmp_path: Path,
) -> None:
    services = make_services(tmp_path)
    intrinsics = {
        camera_id: CameraIntrinsics(
            camera_id=camera_id,
            image_width=1280,
            image_height=720,
            camera_matrix=(900.0, 0.0, 640.0, 0.0, 900.0, 360.0, 0.0, 0.0, 1.0),
            distortion_coefficients=(0.0, 0.0, 0.0, 0.0, 0.0),
            reprojection_error_px=0.4,
        )
        for camera_id in ("phone_left", "phone_right")
    }
    extrinsics = {
        camera_id: CameraExtrinsics(
            camera_id=camera_id,
            world_to_camera_rotation=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            world_to_camera_translation_m=(0.0, 0.0, 1.0),
            camera_position_world_m=(0.0, 0.0, -1.0),
            reprojection_error_px=0.5,
            marker_ids=(10, 11),
        )
        for camera_id in ("phone_left", "phone_right")
    }
    markers = (
        RoomMarkerDefinition(
            "DICT_6X6_250",
            10,
            (
                (-1.0, 1.7, 2.0),
                (-0.8, 1.7, 2.0),
                (-0.8, 1.5, 2.0),
                (-1.0, 1.5, 2.0),
            ),
        ),
    )
    try:
        services.save_marker_definitions(markers, "room-origin")
        for item in intrinsics.values():
            services.save_intrinsics_draft(item)
        for item in extrinsics.values():
            services.save_extrinsics_draft(item)

        profile = services.create_calibration_profile("room-main", "room-origin")
        assert profile.is_valid
        assert profile.calibrated_camera_ids == ("phone_left", "phone_right")
        assert services.calibration_profiles == ("room-main",)
    finally:
        services.close()

    restored = make_services(tmp_path)
    try:
        assert set(restored.intrinsics_drafts) == {"phone_left", "phone_right"}
        assert set(restored.extrinsics_drafts) == {"phone_left", "phone_right"}
        assert restored.marker_definitions == markers
        assert restored.marker_world_frame == "room-origin"
        assert restored.calibration_store.load("room-main").is_valid
    finally:
        restored.close()



def test_headset_marker_config_is_persisted(tmp_path: Path) -> None:
    services = make_services(tmp_path)
    config = HeadsetMarkerConfig(
        dictionary_name="DICT_4X4_50",
        marker_id=23,
        marker_size_m=0.12,
    )
    try:
        services.save_headset_marker_config(config)
    finally:
        services.close()

    restored = make_services(tmp_path)
    try:
        assert restored.headset_marker_config == config
    finally:
        restored.close()
