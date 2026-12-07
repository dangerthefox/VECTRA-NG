from __future__ import annotations

import json
from pathlib import Path

import pytest

from vectra.app.services import AppServiceError, AppServices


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
