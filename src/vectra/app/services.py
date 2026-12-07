from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from vectra.calibration import CalibrationProfile, CalibrationStore, CameraIntrinsics
from vectra.cameras import AndroidCameraHub, CameraManager
from vectra.cameras.synchronization import FrameSynchronizer
from vectra.outputs import LiveOutputController, TrackingSpaceTransform, VRChatOSCOutput
from vectra.providers import (
    Driver4VRAdapter,
    NativeTrackingEngine,
    NativeTrackingProvider,
    ProviderNotFoundError,
    ProviderRegistry,
    TrackingManager,
)
from vectra.tracking import PoseFusionEngine, YoloPoseDetector
from vectra.tracking.postprocessing import (
    CompositePoseProcessor,
    PoseSmoother,
    SkeletonSolver,
)


class AppServiceError(RuntimeError):
    """Raised when a desktop studio service cannot complete an operation."""


class AppServices:
    """Owns shared camera, calibration, provider, and output services for the UI."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        self.data_dir = (
            Path(data_dir) if data_dir is not None else Path.home() / ".vectra-ng"
        )
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self._settings = self._load_settings()

        self.camera_manager = CameraManager()
        self.android_hub = AndroidCameraHub(
            self.camera_manager,
            host="0.0.0.0",
            port=int(self._settings.get("android_port", 8765)),
            auth_token=os.environ.get("VECTRA_CAMERA_TOKEN"),
        )
        try:
            self.android_hub.start()
            self.android_hub_error = ""
        except OSError as exc:
            self.android_hub_error = str(exc)

        self.calibration_store = CalibrationStore(self.data_dir / "calibrations")
        self.calibration_profile: CalibrationProfile | None = None
        self.intrinsics_draft_dir = self.data_dir / "calibration-drafts"
        self.intrinsics_drafts = self._load_intrinsics_drafts()
        self.pose_model_path = str(self._settings.get("pose_model_path", ""))

        self.provider_registry = ProviderRegistry()
        self.provider_registry.register(
            Driver4VRAdapter(
                self._settings.get("driver4vr_path"),
                auto_launch=bool(self._settings.get("driver4vr_auto_launch", False)),
            )
        )
        self.tracking_manager = TrackingManager(self.provider_registry)
        self.native_engine: NativeTrackingEngine | None = None
        self.native_provider: NativeTrackingProvider | None = None

        self.output_controller: LiveOutputController | None = None
        self.output_adapter: VRChatOSCOutput | None = None

    @property
    def calibration_profiles(self) -> tuple[str, ...]:
        return self.calibration_store.list_profiles()

    @property
    def active_provider_id(self) -> str | None:
        return self.tracking_manager.active_provider_id

    def provider_statuses(self) -> dict[str, Any]:
        return self.tracking_manager.provider_statuses()

    def load_calibration(self, profile_id: str) -> CalibrationProfile:
        try:
            profile = self.calibration_store.load(profile_id)
        except (OSError, ValueError) as exc:
            raise AppServiceError(f"Could not load calibration '{profile_id}': {exc}") from exc
        if not profile.is_valid:
            raise AppServiceError(
                "Calibration profile needs at least two calibrated cameras "
                "with reprojection error no greater than 5 px."
            )
        self.calibration_profile = profile
        return profile

    def save_intrinsics_draft(self, intrinsics: CameraIntrinsics) -> None:
        self.intrinsics_draft_dir.mkdir(parents=True, exist_ok=True)
        self.intrinsics_drafts[intrinsics.camera_id] = intrinsics
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", intrinsics.camera_id)
        destination = self.intrinsics_draft_dir / f"{safe_id}.json"
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(asdict(intrinsics), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)

    def _load_intrinsics_drafts(self) -> dict[str, CameraIntrinsics]:
        drafts: dict[str, CameraIntrinsics] = {}
        if not self.intrinsics_draft_dir.exists():
            return drafts
        for path in self.intrinsics_draft_dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    continue
                data["camera_matrix"] = tuple(data["camera_matrix"])
                data["distortion_coefficients"] = tuple(
                    data["distortion_coefficients"]
                )
                intrinsics = CameraIntrinsics(**data)
            except (OSError, KeyError, TypeError, ValueError):
                continue
            drafts[intrinsics.camera_id] = intrinsics
        return drafts

    def save_pose_model_path(self, model_path: str | Path) -> None:
        self.pose_model_path = str(model_path)
        self._settings["pose_model_path"] = self.pose_model_path
        self._save_settings()

    def start_native_tracking(
        self,
        model_path: str | Path | None = None,
        *,
        target_fps: float = 30.0,
    ) -> None:
        profile = self.calibration_profile
        if profile is None or not profile.is_valid:
            raise AppServiceError("Load a valid room calibration profile first.")
        calibrated_ids = set(profile.calibrated_camera_ids)
        camera_ids = tuple(
            camera_id
            for camera_id in self.camera_manager.camera_ids
            if camera_id in calibrated_ids
        )
        if len(camera_ids) < 2:
            raise AppServiceError(
                "Connect at least two cameras that are included in the loaded calibration profile."
            )

        selected_model = Path(model_path or self.pose_model_path)
        if not selected_model.is_file():
            raise AppServiceError("Select a local YOLO pose weights file first.")

        if self.tracking_manager.active_provider_id == "native":
            self.tracking_manager.deactivate()
        try:
            self.provider_registry.unregister("native")
        except ProviderNotFoundError:
            pass

        fusion = PoseFusionEngine(
            profile.camera_intrinsics,
            profile.camera_extrinsics,
        )
        detector = YoloPoseDetector(selected_model)
        engine = NativeTrackingEngine(
            self.camera_manager,
            FrameSynchronizer(max_skew_ms=20.0, min_cameras=2),
            detector,
            fusion,
            target_fps=target_fps,
            camera_ids=camera_ids,
            pose_processor=CompositePoseProcessor((PoseSmoother(), SkeletonSolver())),
        )
        provider = NativeTrackingProvider(engine)
        self.provider_registry.register(provider)
        self.native_engine = engine
        self.native_provider = provider
        self.tracking_manager.activate("native")

    def start_driver4vr(self) -> None:
        self.tracking_manager.activate("driver4vr")

    def stop_tracking(self) -> None:
        self.stop_vrchat_output()
        self.tracking_manager.deactivate()

    def start_vrchat_output(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 9000,
        enabled_tracker_ids: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8),
        transform: TrackingSpaceTransform | None = None,
    ) -> None:
        provider = self.tracking_manager.active_provider
        if provider is None or not provider.status().running:
            raise AppServiceError("Start a tracking provider before enabling VRChat output.")
        if not provider.status().pose_feed_connected:
            raise AppServiceError(
                "Wait for a fresh fused 3D pose before enabling VRChat output."
            )
        self.stop_vrchat_output()
        adapter = VRChatOSCOutput(
            host,
            port,
            transform=transform,
            enabled_tracker_ids=enabled_tracker_ids,
        )
        controller = LiveOutputController(provider, adapter)
        try:
            controller.start()
        except Exception:
            adapter.close()
            raise
        self.output_adapter = adapter
        self.output_controller = controller

    def stop_vrchat_output(self) -> None:
        if self.output_controller is not None:
            self.output_controller.stop()
            self.output_controller = None
        if self.output_adapter is not None:
            self.output_adapter.close()
            self.output_adapter = None

    def close(self) -> None:
        self.stop_vrchat_output()
        self.tracking_manager.deactivate()
        self.android_hub.stop()
        self.camera_manager.stop_all()

    def _load_settings(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return {}
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_settings(self) -> None:
        temporary = self.settings_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self._settings, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.settings_path)
