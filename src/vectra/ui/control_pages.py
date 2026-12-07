from __future__ import annotations

from pathlib import Path
from threading import Thread

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from vectra.app.services import AppServiceError, AppServices


def _panel() -> QFrame:
    frame = QFrame()
    frame.setObjectName("panel")
    return frame


def _heading(title: str, description: str) -> QVBoxLayout:
    layout = QVBoxLayout()
    title_label = QLabel(title)
    title_label.setStyleSheet("font-size: 20pt; font-weight: 700;")
    description_label = QLabel(description)
    description_label.setObjectName("muted")
    layout.addWidget(title_label)
    layout.addWidget(description_label)
    return layout


class CalibrationPage(QWidget):
    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            _heading(
                "Room calibration",
                "Load a saved multi-camera calibration profile before enabling tracking.",
            )
        )

        card = _panel()
        layout = QVBoxLayout(card)
        row = QHBoxLayout()
        self.profile_select = QComboBox()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_profiles)
        load = QPushButton("Load profile")
        load.setObjectName("primary")
        load.clicked.connect(self.load_profile)
        import_button = QPushButton("Import JSON…")
        import_button.clicked.connect(self.import_profile)
        row.addWidget(self.profile_select, 1)
        row.addWidget(refresh)
        row.addWidget(load)
        row.addWidget(import_button)
        layout.addLayout(row)
        self.profile_status = QLabel("No calibration profile loaded.")
        self.profile_status.setObjectName("muted")
        self.profile_status.setWordWrap(True)
        layout.addWidget(self.profile_status)
        root.addWidget(card)

        instructions = _panel()
        info = QVBoxLayout(instructions)
        info.addWidget(QLabel("CALIBRATION REQUIREMENTS"))
        details = QLabel(
            "1. Calibrate each camera's intrinsics with at least 8 chessboard views.\n"
            "2. Define the known 3D corners of fixed room ArUco markers.\n"
            "3. Solve camera-to-room extrinsics for at least two cameras.\n"
            "4. Save the profile under the VECTRA calibration directory.\n\n"
            "The calibration solvers and JSON profile storage are implemented. "
            "The guided capture and marker-placement editor are still being built."
        )
        details.setWordWrap(True)
        info.addWidget(details)
        root.addWidget(instructions)
        root.addStretch(1)
        self.refresh_profiles()

    def refresh_profiles(self) -> None:
        selected = self.profile_select.currentData()
        self.profile_select.clear()
        for profile_id in self._services.calibration_profiles:
            self.profile_select.addItem(profile_id, profile_id)
        index = self.profile_select.findData(selected)
        if index >= 0:
            self.profile_select.setCurrentIndex(index)
        if self.profile_select.count() == 0:
            self.profile_status.setText(
                "No saved profiles found. Use the calibration API to create one; "
                "the guided wizard is not connected yet."
            )

    def import_profile(self) -> None:
        source, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Import VECTRA calibration profile",
            str(Path.home()),
            "Calibration profiles (*.json);;All files (*.*)",
        )
        if not source:
            return
        source_path = Path(source)
        try:
            from vectra.calibration import CalibrationStore

            profile = CalibrationStore(source_path.parent).load(source_path.stem)
            self._services.calibration_store.save(profile)
        except Exception as exc:
            self.profile_status.setText(f"Profile import failed: {exc}")
            return
        self.refresh_profiles()
        self.profile_select.setCurrentIndex(
            self.profile_select.findData(profile.profile_id)
        )
        self.profile_status.setText(f"Imported calibration profile {profile.profile_id}.")

    def load_profile(self) -> None:
        profile_id = self.profile_select.currentData()
        if not isinstance(profile_id, str):
            self.profile_status.setText("Select a saved calibration profile.")
            return
        try:
            profile = self._services.load_calibration(profile_id)
        except AppServiceError as exc:
            self.profile_status.setText(str(exc))
            return
        cameras = ", ".join(profile.calibrated_camera_ids)
        self.profile_status.setText(
            f"Loaded {profile.profile_id} · "
            f"{len(profile.calibrated_camera_ids)} calibrated cameras: {cameras}"
        )


class ProvidersPage(QWidget):
    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        self._operation_thread: Thread | None = None
        self._operation_result: str | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            _heading(
                "Tracking providers",
                "Select one active tracking engine. Provider switching is exclusive.",
            )
        )

        actions = _panel()
        action_layout = QVBoxLayout(actions)
        buttons = QHBoxLayout()
        native = QPushButton("Start VECTRA Native")
        native.setObjectName("primary")
        native.clicked.connect(self.start_native)
        driver4vr = QPushButton("Start Driver4VR")
        driver4vr.clicked.connect(self.start_driver4vr)
        stop = QPushButton("Stop provider")
        stop.clicked.connect(self.stop_provider)
        buttons.addWidget(native)
        buttons.addWidget(driver4vr)
        buttons.addWidget(stop)
        action_layout.addLayout(buttons)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("muted")
        action_layout.addWidget(self.status_label)
        root.addWidget(actions)
        root.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(750)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start()
        self.refresh_status()

    def start_native(self) -> None:
        if self._operation_thread is not None and self._operation_thread.is_alive():
            self.status_label.setText("Native tracking startup is already in progress.")
            return
        self._operation_result = None
        self.status_label.setText("Loading pose model and starting native cameras…")
        self._operation_thread = Thread(
            target=self._start_native_worker,
            name="vectra-ui-native-start",
            daemon=True,
        )
        self._operation_thread.start()

    def _start_native_worker(self) -> None:
        try:
            self._services.start_native_tracking()
        except Exception as exc:
            self._operation_result = f"Native tracking could not start: {exc}"
        else:
            self._operation_result = "VECTRA Native tracking started."

    def start_driver4vr(self) -> None:
        try:
            self._services.start_driver4vr()
        except Exception as exc:
            self.status_label.setText(f"Driver4VR could not start: {exc}")
        self.refresh_status()

    def stop_provider(self) -> None:
        if self._operation_thread is not None and self._operation_thread.is_alive():
            self.status_label.setText("Wait for native startup to finish.")
            return
        self._services.stop_tracking()
        self.refresh_status()

    def refresh_status(self) -> None:
        lines = [f"Active provider: {self._services.active_provider_id or 'none'}"]
        if self._operation_thread is not None and self._operation_thread.is_alive():
            lines.append("VECTRA Native startup is in progress…")
        if self._operation_result is not None:
            lines.append(self._operation_result)
            self._operation_result = None
        statuses = self._services.provider_statuses()
        if self._services.native_provider is None:
            lines.append("VECTRA Native: not configured")
        for provider_id, status in sorted(statuses.items()):
            lines.append(f"{provider_id}: {status.state.value} · {status.detail}")
        self.status_label.setText("\n".join(lines))


class TrackingPage(QWidget):
    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            _heading(
                "Body tracking",
                "Live 3D pose status from the active provider.",
            )
        )
        card = _panel()
        layout = QVBoxLayout(card)
        self.pose_status = QLabel("No fused 3D pose available.")
        self.pose_status.setWordWrap(True)
        layout.addWidget(self.pose_status)
        root.addWidget(card)
        root.addStretch(1)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start()

    def refresh_status(self) -> None:
        pose = self._services.tracking_manager.latest_pose()
        if pose is None:
            detail = "No fresh fused 3D pose available."
            if self._services.native_engine is not None:
                if self._services.native_engine.last_error:
                    detail += "\n" + self._services.native_engine.last_error
            self.pose_status.setText(detail)
            return
        self.pose_status.setText(
            f"3D pose active · {len(pose.keypoints)} joints · "
            f"quality {pose.quality:.2f} · timestamp {pose.timestamp_ns}"
        )


class OutputPage(QWidget):
    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            _heading(
                "VRChat OSC output",
                "Send validated tracker positions to the local VRChat OSC receiver.",
            )
        )

        card = _panel()
        layout = QVBoxLayout(card)
        form = QFormLayout()
        self.host_input = QLineEdit("127.0.0.1")
        self.port_input = QSpinBox()
        self.port_input.setRange(1, 65535)
        self.port_input.setValue(9000)
        self.trackers_input = QLineEdit("1,2,3,4,5,6,7,8")
        form.addRow("OSC host", self.host_input)
        form.addRow("OSC port", self.port_input)
        form.addRow("Tracker IDs (1–8)", self.trackers_input)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        start = QPushButton("Enable VRChat output")
        start.setObjectName("primary")
        start.clicked.connect(self.start_output)
        stop = QPushButton("Disable output")
        stop.clicked.connect(self.stop_output)
        buttons.addWidget(start)
        buttons.addWidget(stop)
        layout.addLayout(buttons)
        self.output_status = QLabel("Output is stopped and locked.")
        self.output_status.setWordWrap(True)
        self.output_status.setObjectName("muted")
        layout.addWidget(self.output_status)
        root.addWidget(card)
        root.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start()

    def start_output(self) -> None:
        try:
            tracker_ids = tuple(
                int(item.strip())
                for item in self.trackers_input.text().split(",")
                if item.strip()
            )
            if not tracker_ids:
                raise ValueError("Select at least one body tracker ID.")
            self._services.start_vrchat_output(
                host=self.host_input.text().strip(),
                port=self.port_input.value(),
                enabled_tracker_ids=tracker_ids,
            )
            self.output_status.setText("VRChat OSC output enabled.")
        except Exception as exc:
            self.output_status.setText(f"Output remains locked: {exc}")
        self.refresh_status()

    def stop_output(self) -> None:
        self._services.stop_vrchat_output()
        self.output_status.setText("VRChat OSC output stopped.")
        self.refresh_status()

    def refresh_status(self) -> None:
        controller = self._services.output_controller
        if controller is None:
            return
        if controller.last_error:
            self.output_status.setText("Output warning: " + controller.last_error)
        elif controller.is_running:
            self.output_status.setText("VRChat OSC output is live.")


class SettingsPage(QWidget):
    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            _heading(
                "Settings",
                "Configure the local pose model and camera network receiver.",
            )
        )
        card = _panel()
        layout = QVBoxLayout(card)
        form = QFormLayout()
        self.model_path_input = QLineEdit(services.pose_model_path)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse_model)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_path_input, 1)
        model_row.addWidget(browse)
        form.addRow("YOLO pose weights", model_row)
        layout.addLayout(form)
        save = QPushButton("Save settings")
        save.setObjectName("primary")
        save.clicked.connect(self.save_settings)
        layout.addWidget(save)
        self.settings_status = QLabel("Pose weights must be a local YOLO pose model file.")
        self.settings_status.setObjectName("muted")
        self.settings_status.setWordWrap(True)
        layout.addWidget(self.settings_status)
        root.addWidget(card)

        network = _panel()
        network_layout = QVBoxLayout(network)
        network_layout.addWidget(QLabel("ANDROID CAMERA NETWORK"))
        network_layout.addWidget(
            QLabel(
                f"TCP receiver: 0.0.0.0:{services.android_hub.bound_port}\n"
                f"Status: {'listening' if services.android_hub.is_running else 'offline'}\n"
                "Set VECTRA_CAMERA_TOKEN before launch to require a shared phone token."
            )
        )
        root.addWidget(network)
        root.addStretch(1)

    def browse_model(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Select YOLO pose weights",
            str(Path.home()),
            "YOLO weights (*.pt *.onnx);;All files (*.*)",
        )
        if path:
            self.model_path_input.setText(path)

    def save_settings(self) -> None:
        path = self.model_path_input.text().strip()
        self._services.save_pose_model_path(path)
        self.settings_status.setText(
            f"Saved pose model path: {path or '(not configured)'}"
        )
