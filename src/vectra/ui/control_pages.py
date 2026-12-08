from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from threading import Thread
from typing import Any

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from vectra.app.services import AppServiceError, AppServices
from vectra.tracking.headset import HeadsetMarkerConfig
from vectra.calibration import (
    ChessboardCalibrator,
    MultiDictionaryArucoDetector,
    RoomMarkerDefinition,
    estimate_camera_extrinsics,
)
from vectra.cameras import OpenCVCameraSource, discover_local_cameras
from vectra.cameras.base import CameraError, CameraFrame, CameraUnavailableError
from vectra.core.models import Pose3D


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
    """Guided chessboard intrinsics capture plus calibration profile management."""

    def __init__(self, services: AppServices) -> None:
        super().__init__()
        self._services = services
        self._cv2: Any = None
        self._active_camera_id: str | None = None
        self._latest_frame: CameraFrame | None = None
        self._calibrator: ChessboardCalibrator | None = None
        self._calibrators: dict[str, ChessboardCalibrator] = {}
        self._aruco_detector = MultiDictionaryArucoDetector()
        self._auto_intrinsics = False
        self._auto_extrinsics = False
        self._auto_capture_timer = QTimer(self)
        self._auto_capture_timer.setInterval(650)
        self._auto_capture_timer.timeout.connect(self._auto_capture_step)
        self._auto_extrinsics_timer = QTimer(self)
        self._auto_extrinsics_timer.setInterval(700)
        self._auto_extrinsics_timer.timeout.connect(self._auto_extrinsics_step)
        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(33)
        self._capture_timer.timeout.connect(self._read_calibration_frame)
        self._camera_refresh_timer = QTimer(self)
        self._camera_refresh_timer.setInterval(1000)
        self._camera_refresh_timer.timeout.connect(self.refresh_camera_list)

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        root = QVBoxLayout(content)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)
        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        root.addLayout(
            _heading(
                "Room calibration",
                (
                    "Capture camera intrinsics, then load a room profile with "
                    "solved marker extrinsics."
                ),
            )
        )

        capture_card = _panel()
        capture_layout = QVBoxLayout(capture_card)
        capture_layout.addWidget(QLabel("1 · CAMERA INTRINSICS"))
        controls = QGridLayout()
        self.camera_select = QComboBox()
        refresh_cameras = QPushButton("Refresh cameras")
        refresh_cameras.clicked.connect(self.refresh_cameras)
        start = QPushButton("Start camera")
        start.setObjectName("primary")
        start.clicked.connect(self.start_capture)
        stop = QPushButton("Stop camera")
        stop.clicked.connect(self.stop_capture)
        capture = QPushButton("Capture view")
        capture.clicked.connect(self.capture_view)
        solve = QPushButton("Solve intrinsics")
        solve.clicked.connect(self.solve_intrinsics)
        reset = QPushButton("Reset samples")
        reset.clicked.connect(self.reset_samples)
        self.auto_intrinsics_button = QPushButton("Start auto calibration")
        self.auto_intrinsics_button.setObjectName("primary")
        self.auto_intrinsics_button.setCheckable(True)
        self.auto_intrinsics_button.toggled.connect(self.toggle_auto_intrinsics)
        controls.addWidget(self.camera_select, 0, 0, 1, 2)
        controls.addWidget(refresh_cameras, 0, 2)
        controls.addWidget(start, 1, 0)
        controls.addWidget(stop, 1, 1)
        controls.addWidget(capture, 1, 2)
        controls.addWidget(solve, 2, 0)
        controls.addWidget(reset, 2, 1)
        controls.addWidget(self.auto_intrinsics_button, 2, 2)
        capture_layout.addLayout(controls)
        marker_controls = QHBoxLayout()
        solve_extrinsics = QPushButton("Solve room pose now")
        solve_extrinsics.clicked.connect(self.solve_extrinsics)
        self.auto_extrinsics_button = QPushButton("Auto-detect room markers")
        self.auto_extrinsics_button.setCheckable(True)
        self.auto_extrinsics_button.toggled.connect(self.toggle_auto_extrinsics)
        marker_controls.addWidget(solve_extrinsics)
        marker_controls.addWidget(self.auto_extrinsics_button)
        capture_layout.addLayout(marker_controls)

        self.capture_preview = QLabel(
            "Start a camera to view the 9 × 6 inner-corner chessboard (24 mm squares)."
        )
        self.capture_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.capture_preview.setMinimumSize(240, 220)
        self.capture_preview.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.capture_preview.setObjectName("preview")
        capture_layout.addWidget(self.capture_preview, 1)
        self.capture_status = QLabel(
            "Collect at least 8 varied chessboard views for each camera."
        )
        self.capture_status.setObjectName("muted")
        self.capture_status.setWordWrap(True)
        capture_layout.addWidget(self.capture_status)
        auto_help = QLabel(
            "Auto calibration watches for the 9 × 6 chessboard and collects varied "
            "views while you slowly move and tilt it. It solves after 12 accepted views. "
            "For room pose, first save accurate marker corner coordinates and solve "
            "intrinsics; auto-detection then solves when at least two known room markers "
            "are visible together."
        )
        auto_help.setWordWrap(True)
        auto_help.setObjectName("muted")
        capture_layout.addWidget(auto_help)
        self.draft_status = QLabel()
        self.draft_status.setObjectName("muted")
        self.draft_status.setWordWrap(True)
        capture_layout.addWidget(self.draft_status)
        self.marker_status = QLabel(
            f"{len(self._services.marker_definitions)} room marker definition(s) loaded."
        )
        self.marker_status.setObjectName("muted")
        self.marker_status.setWordWrap(True)
        capture_layout.addWidget(self.marker_status)
        root.addWidget(capture_card)

        marker_card = _panel()
        marker_layout = QVBoxLayout(marker_card)
        marker_layout.addWidget(QLabel("2 · ROOM MARKER LAYOUT"))
        marker_help = QLabel(
            "Edit fixed room-marker geometry in meters. Each marker needs four 3D "
            "corners in ArUco corner order: top-left, top-right, bottom-right, "
            "bottom-left as viewed from the marker's printed face. Use a consistent "
            "room coordinate frame for every camera."
        )
        marker_help.setWordWrap(True)
        marker_help.setObjectName("muted")
        marker_layout.addWidget(marker_help)
        marker_form = QGridLayout()
        self.marker_list = QComboBox()
        self.marker_list.currentIndexChanged.connect(self.load_marker_fields)
        marker_form.addWidget(QLabel("Marker"), 0, 0)
        marker_form.addWidget(self.marker_list, 0, 1, 1, 3)
        self.marker_dictionary = QComboBox()
        self.marker_dictionary.addItems(["DICT_6X6_250", "DICT_4X4_50"])
        self.marker_id = QSpinBox()
        self.marker_id.setRange(0, 9999)
        marker_form.addWidget(QLabel("Dictionary"), 1, 0)
        marker_form.addWidget(self.marker_dictionary, 1, 1)
        marker_form.addWidget(QLabel("Marker ID"), 1, 2)
        marker_form.addWidget(self.marker_id, 1, 3)
        self.marker_corner_inputs: list[tuple[QDoubleSpinBox, QDoubleSpinBox, QDoubleSpinBox]] = []
        for corner_index, corner_name in enumerate(
            ("Top-left", "Top-right", "Bottom-right", "Bottom-left")
        ):
            marker_form.addWidget(QLabel(corner_name), corner_index + 2, 0)
            fields: list[QDoubleSpinBox] = []
            for axis_index, axis in enumerate(("X", "Y", "Z")):
                field = QDoubleSpinBox()
                field.setRange(-1000.0, 1000.0)
                field.setDecimals(4)
                field.setSingleStep(0.01)
                field.setSuffix(" m")
                field.setPrefix(axis + " ")
                marker_form.addWidget(field, corner_index + 2, axis_index + 1)
                fields.append(field)
            self.marker_corner_inputs.append((fields[0], fields[1], fields[2]))
        marker_layout.addLayout(marker_form)
        marker_actions = QGridLayout()
        add_marker = QPushButton("Add marker")
        add_marker.clicked.connect(self.add_marker)
        update_marker = QPushButton("Update selected")
        update_marker.setObjectName("primary")
        update_marker.clicked.connect(self.update_marker)
        remove_marker = QPushButton("Remove selected")
        remove_marker.clicked.connect(self.remove_marker)
        import_markers = QPushButton("Import JSON…")
        import_markers.clicked.connect(self.import_marker_layout)
        apply_markers = QPushButton("Apply & save layout")
        apply_markers.setObjectName("primary")
        apply_markers.clicked.connect(self.apply_marker_layout)
        export_markers = QPushButton("Export JSON…")
        export_markers.clicked.connect(self.export_marker_layout)
        for column, button in enumerate((add_marker, update_marker, remove_marker)):
            marker_actions.addWidget(button, 0, column)
        for column, button in enumerate((import_markers, apply_markers, export_markers)):
            marker_actions.addWidget(button, 1, column)
        marker_layout.addLayout(marker_actions)
        root.addWidget(marker_card)

        profile_card = _panel()
        profile_layout = QVBoxLayout(profile_card)
        profile_layout.addWidget(QLabel("3 · ROOM PROFILE"))
        profile_form = QFormLayout()
        self.profile_id_input = QLineEdit("room-main")
        self.world_frame_input = QLineEdit(self._services.marker_world_frame)
        profile_form.addRow("Profile ID", self.profile_id_input)
        profile_form.addRow("World frame", self.world_frame_input)
        profile_layout.addLayout(profile_form)
        create_profile = QPushButton("Build profile from solved cameras")
        create_profile.setObjectName("primary")
        create_profile.clicked.connect(self.create_profile)
        profile_layout.addWidget(create_profile)
        row = QGridLayout()
        self.profile_select = QComboBox()
        refresh = QPushButton("Refresh profiles")
        refresh.clicked.connect(self.refresh_profiles)
        load = QPushButton("Load profile")
        load.setObjectName("primary")
        load.clicked.connect(self.load_profile)
        import_button = QPushButton("Import JSON…")
        import_button.clicked.connect(self.import_profile)
        row.addWidget(self.profile_select, 0, 0, 1, 3)
        row.addWidget(refresh, 1, 0)
        row.addWidget(load, 1, 1)
        row.addWidget(import_button, 1, 2)
        profile_layout.addLayout(row)
        self.profile_status = QLabel("No calibration profile loaded.")
        self.profile_status.setObjectName("muted")
        self.profile_status.setWordWrap(True)
        profile_layout.addWidget(self.profile_status)
        root.addWidget(profile_card)

        instructions = _panel()
        info = QVBoxLayout(instructions)
        info.addWidget(QLabel("ROOM EXTRINSICS"))
        details = QLabel(
            "After intrinsics are solved, measure and enter the 3D corners of fixed "
            "room ArUco markers in the editor above, then solve each camera's room "
            "pose. A valid profile needs at least two cameras with both intrinsics "
            "and extrinsics. Live output remains locked until a valid profile is loaded."
        )
        details.setWordWrap(True)
        info.addWidget(details)
        root.addWidget(instructions)
        root.addStretch(1)

        self.refresh_cameras()
        self.refresh_profiles()
        self._marker_rows = [
            {
                "dictionary_name": marker.dictionary_name,
                "marker_id": marker.marker_id,
                "corners_world_m": [list(point) for point in marker.corners_world_m],
            }
            for marker in self._services.marker_definitions
        ]
        if not self._marker_rows:
            self._marker_rows = [
                {
                    "dictionary_name": "DICT_6X6_250",
                    "marker_id": 0,
                    "corners_world_m": [
                        [-0.05, 0.05, 1.5],
                        [0.05, 0.05, 1.5],
                        [0.05, -0.05, 1.5],
                        [-0.05, -0.05, 1.5],
                    ],
                }
            ]
        self._refresh_marker_list()
        self._refresh_draft_status()
        self._camera_refresh_timer.start()

    def refresh_cameras(self) -> None:
        if importlib.util.find_spec("cv2") is not None:
            registered = set(self._services.camera_manager.camera_ids)
            for device in discover_local_cameras():
                if device.device_id not in registered:
                    self._services.camera_manager.register(OpenCVCameraSource(device))
        self.refresh_camera_list()

    def refresh_camera_list(self) -> None:
        selected = self.camera_select.currentData()
        self.camera_select.blockSignals(True)
        self.camera_select.clear()
        self.camera_select.addItem("Select a camera", None)
        for device in self._services.camera_manager.devices:
            self.camera_select.addItem(
                f"{device.name} · {device.backend}",
                device.device_id,
            )
        index = self.camera_select.findData(selected)
        if index >= 0:
            self.camera_select.setCurrentIndex(index)
        self.camera_select.blockSignals(False)

    def start_capture(self) -> None:
        if self._services.active_provider_id is not None:
            self.capture_status.setText(
                "Stop the active tracking provider before starting calibration capture."
            )
            return
        camera_id = self.camera_select.currentData()
        if not isinstance(camera_id, str) or not camera_id:
            self.capture_status.setText("Select a camera first.")
            return
        if importlib.util.find_spec("cv2") is None:
            self.capture_status.setText(
                'OpenCV is required. Run: python -m pip install -e ".[vision]"'
            )
            return
        import cv2  # type: ignore[import-not-found]

        self._cv2 = cv2
        if self._active_camera_id is not None:
            self.stop_capture()
        calibrator = self._calibrators.get(camera_id)
        if calibrator is None:
            calibrator = ChessboardCalibrator(
                camera_id,
                columns=9,
                rows=6,
                square_size_m=0.024,
                minimum_views=8,
                min_corner_shift_px=6.0,
            )
            self._calibrators[camera_id] = calibrator
        self._calibrator = calibrator
        self._latest_frame = None
        try:
            self._services.camera_manager.start(camera_id)
        except (CameraUnavailableError, KeyError) as exc:
            self.capture_status.setText(f"Could not start camera: {exc}")
            return
        self._active_camera_id = camera_id
        self._capture_timer.start()
        self.capture_status.setText(
            "Move the checkerboard through different distances, tilts, and image positions."
        )

    def _read_calibration_frame(self) -> None:
        if self._active_camera_id is None or self._cv2 is None:
            return
        try:
            frame = self._services.camera_manager.read(self._active_camera_id)
        except (CameraError, KeyError) as exc:
            self.capture_status.setText(f"Camera disconnected: {exc}")
            self.stop_capture()
            return
        if frame is None:
            return
        self._latest_frame = frame
        rgb = self._cv2.cvtColor(frame.image, self._cv2.COLOR_BGR2RGB)
        height, width, channels = rgb.shape
        image = QImage(
            rgb.data, width, height, channels * width, QImage.Format.Format_RGB888
        ).copy()
        self.capture_preview.setPixmap(
            QPixmap.fromImage(image).scaled(
                self.capture_preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def toggle_auto_intrinsics(self, enabled: bool) -> None:
        self._auto_intrinsics = enabled
        if enabled:
            if self._active_camera_id is None:
                self.auto_intrinsics_button.setChecked(False)
                self.capture_status.setText("Start a camera before auto calibration.")
                return
            if self._calibrator is None:
                self.auto_intrinsics_button.setChecked(False)
                self.capture_status.setText("Select and start a camera first.")
                return
            self._auto_capture_timer.start()
            self.auto_intrinsics_button.setText("Stop auto calibration")
            self.capture_status.setText(
                "Auto calibration running. Move the chessboard slowly through different "
                "angles, distances and image positions."
            )
        else:
            self._auto_capture_timer.stop()
            self.auto_intrinsics_button.setText("Start auto calibration")

    def _auto_capture_step(self) -> None:
        if not self._auto_intrinsics or self._calibrator is None or self._latest_frame is None:
            return
        accepted = self._calibrator.add_frame(self._latest_frame.image)
        count = self._calibrator.sample_count
        self.capture_status.setText(
            f"Auto calibration · {count}/12 useful views captured. "
            "Keep moving the board to new angles and positions."
        )
        if count >= 12:
            self.toggle_auto_intrinsics(False)
            self.auto_intrinsics_button.setChecked(False)
            self.solve_intrinsics()
        elif not accepted and count == 0:
            self.capture_status.setText(
                "Looking for the full 9 × 6 chessboard. Keep all inner corners visible."
            )

    def toggle_auto_extrinsics(self, enabled: bool) -> None:
        self._auto_extrinsics = enabled
        if enabled:
            if self._active_camera_id is None:
                self.auto_extrinsics_button.setChecked(False)
                self.marker_status.setText("Start a camera before auto room-pose detection.")
                return
            if self._services.intrinsics_drafts.get(self._active_camera_id) is None:
                self.auto_extrinsics_button.setChecked(False)
                self.marker_status.setText("Solve this camera's intrinsics first.")
                return
            if not self._services.marker_definitions:
                self.auto_extrinsics_button.setChecked(False)
                self.marker_status.setText("Save a room-marker layout first.")
                return
            self._auto_extrinsics_timer.start()
            self.auto_extrinsics_button.setText("Stop auto-detection")
            self.marker_status.setText(
                "Scanning for at least two known room markers in the live camera view…"
            )
        else:
            self._auto_extrinsics_timer.stop()
            self.auto_extrinsics_button.setText("Auto-detect room markers")

    def _auto_extrinsics_step(self) -> None:
        if not self._auto_extrinsics or self._latest_frame is None:
            return
        try:
            observations = self._aruco_detector.detect(self._latest_frame.image)
            known = {
                (item.dictionary_name, item.marker_id)
                for item in observations
                if any(
                    marker.dictionary_name == item.dictionary_name
                    and marker.marker_id == item.marker_id
                    for marker in self._services.marker_definitions
                )
            }
            if len(known) < 2:
                self.marker_status.setText(
                    f"Auto room-pose scan · found {len(known)} known marker(s); "
                    "show at least two at once."
                )
                return
            if self.solve_extrinsics(observations=observations):
                self.toggle_auto_extrinsics(False)
                self.auto_extrinsics_button.setChecked(False)
        except Exception as exc:
            self.marker_status.setText(f"Auto room-pose scan: {exc}")

    def capture_view(self) -> None:
        if (
            self._active_camera_id is None
            or self._calibrator is None
            or self._latest_frame is None
        ):
            self.capture_status.setText("Start a camera before capturing calibration views.")
            return
        accepted = self._calibrator.add_frame(self._latest_frame.image)
        if accepted:
            self.capture_status.setText(
                f"Accepted chessboard view {self._calibrator.sample_count}/8."
            )
        else:
            self.capture_status.setText(
                (
                    "Chessboard not detected or view too similar. Change the board "
                    "angle, distance, or image position."
                )
            )

    def reset_samples(self) -> None:
        if self._calibrator is None:
            self.capture_status.setText("Select and start a camera first.")
            return
        self._calibrator.reset()
        self.capture_status.setText("Chessboard sample collection reset for this camera.")

    def solve_intrinsics(self) -> None:
        if self._calibrator is None or self._latest_frame is None:
            self.capture_status.setText("Start capture and collect chessboard views first.")
            return
        height, width = self._latest_frame.image.shape[:2]
        try:
            intrinsics = self._calibrator.calibrate(width, height)
            self._services.save_intrinsics_draft(intrinsics)
        except Exception as exc:
            self.capture_status.setText(f"Intrinsic calibration failed: {exc}")
            return
        self.capture_status.setText(
            f"Solved {intrinsics.camera_id} · RMS reprojection error "
            f"{intrinsics.reprojection_error_px:.3f} px."
        )
        self._refresh_draft_status()

    def stop_capture(self) -> None:
        self.toggle_auto_intrinsics(False)
        self.toggle_auto_extrinsics(False)
        self._capture_timer.stop()
        if self._active_camera_id is not None:
            try:
                self._services.camera_manager.stop(self._active_camera_id)
            except KeyError:
                pass
            self._active_camera_id = None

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
                "No saved profiles found. Import a complete profile after solving room extrinsics."
            )

    def _marker_definitions_from_controls(self) -> list[dict[str, Any]]:
        if not hasattr(self, "marker_list"):
            return []
        return getattr(self, "_marker_rows", [])

    def _refresh_marker_list(self, selected: int = 0) -> None:
        self.marker_list.blockSignals(True)
        self.marker_list.clear()
        rows = self._marker_definitions_from_controls()
        for row in rows:
            self.marker_list.addItem(
                f"{row['dictionary_name']} · ID {row['marker_id']}"
            )
        if rows:
            self.marker_list.setCurrentIndex(max(0, min(selected, len(rows) - 1)))
        self.marker_list.blockSignals(False)
        self.load_marker_fields(self.marker_list.currentIndex())

    def load_marker_fields(self, index: int) -> None:
        rows = self._marker_definitions_from_controls()
        if index < 0 or index >= len(rows):
            return
        row = rows[index]
        dictionary_index = self.marker_dictionary.findText(row["dictionary_name"])
        if dictionary_index < 0:
            self.marker_dictionary.addItem(row["dictionary_name"])
            dictionary_index = self.marker_dictionary.findText(row["dictionary_name"])
        self.marker_dictionary.setCurrentIndex(dictionary_index)
        self.marker_id.setValue(int(row["marker_id"]))
        for fields, point in zip(self.marker_corner_inputs, row["corners_world_m"]):
            for field, coordinate in zip(fields, point):
                field.setValue(float(coordinate))

    def _read_marker_fields(self) -> dict[str, Any]:
        return {
            "dictionary_name": self.marker_dictionary.currentText(),
            "marker_id": self.marker_id.value(),
            "corners_world_m": [
                [axis.value() for axis in fields]
                for fields in self.marker_corner_inputs
            ],
        }

    def add_marker(self) -> None:
        row = self._read_marker_fields()
        rows = self._marker_definitions_from_controls()
        if any(
            item["dictionary_name"] == row["dictionary_name"]
            and item["marker_id"] == row["marker_id"]
            for item in rows
        ):
            self.marker_status.setText("That dictionary and marker ID already exist.")
            return
        rows.append(row)
        self._marker_rows = rows
        self._refresh_marker_list(len(rows) - 1)
        self.marker_status.setText("Marker added. Apply & save layout to persist it.")

    def update_marker(self) -> None:
        index = self.marker_list.currentIndex()
        rows = self._marker_definitions_from_controls()
        if index < 0 or index >= len(rows):
            self.marker_status.setText("Select a marker to update.")
            return
        row = self._read_marker_fields()
        if any(
            other_index != index
            and item["dictionary_name"] == row["dictionary_name"]
            and item["marker_id"] == row["marker_id"]
            for other_index, item in enumerate(rows)
        ):
            self.marker_status.setText("That dictionary and marker ID already exist.")
            return
        rows[index] = row
        self._marker_rows = rows
        self._refresh_marker_list(index)
        self.marker_status.setText("Marker updated. Apply & save layout to persist it.")

    def remove_marker(self) -> None:
        index = self.marker_list.currentIndex()
        rows = self._marker_definitions_from_controls()
        if index < 0 or index >= len(rows):
            self.marker_status.setText("Select a marker to remove.")
            return
        rows.pop(index)
        self._marker_rows = rows
        self._refresh_marker_list(max(0, index - 1))
        self.marker_status.setText("Marker removed. Apply & save layout to persist it.")

    def _marker_layout_json(self) -> str:
        markers = [
            {
                "dictionary_name": marker.dictionary_name,
                "marker_id": marker.marker_id,
                "corners_world_m": marker.corners_world_m,
            }
            for marker in self._services.marker_definitions
        ]
        return json.dumps(
            {
                "format_version": 1,
                "world_frame": self._services.marker_world_frame,
                "markers": markers,
            },
            indent=2,
        )

    def _parse_marker_editor(self) -> tuple[str, tuple[RoomMarkerDefinition, ...]]:
        world_frame = self.world_frame_input.text().strip()
        if not world_frame:
            raise ValueError("World frame name cannot be empty.")
        rows = self._marker_definitions_from_controls()
        if not rows:
            raise ValueError("Add at least one room marker.")
        definitions: list[RoomMarkerDefinition] = []
        identities: set[tuple[str, int]] = set()
        for index, item in enumerate(rows):
            dictionary_name = str(item["dictionary_name"]).strip()
            marker_id = int(item["marker_id"])
            identity = (dictionary_name, marker_id)
            if not dictionary_name or marker_id < 0:
                raise ValueError(f"Marker {index + 1} needs a dictionary and non-negative ID.")
            if identity in identities:
                raise ValueError(f"Duplicate marker: {dictionary_name} / ID {marker_id}.")
            identities.add(identity)
            definitions.append(
                RoomMarkerDefinition(
                    dictionary_name=dictionary_name,
                    marker_id=marker_id,
                    corners_world_m=tuple(
                        (float(point[0]), float(point[1]), float(point[2]))
                        for point in item["corners_world_m"]
                    ),
                )
            )
        return world_frame, tuple(definitions)

    def apply_marker_layout(self) -> bool:
        try:
            world_frame, definitions = self._parse_marker_editor()
            self._services.save_marker_definitions(definitions, world_frame)
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            self.marker_status.setText(f"Marker layout not saved: {exc}")
            return False
        self.world_frame_input.setText(world_frame)
        self.marker_status.setText(
            f"Saved {len(definitions)} room markers in world frame '{world_frame}'."
        )
        return True

    def import_marker_layout(self) -> None:
        source, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Load room marker layout",
            str(Path.home()),
            "Room marker layouts (*.json);;All files (*.*)",
        )
        if not source:
            return
        try:
            payload = json.loads(Path(source).read_text(encoding="utf-8"))
            items = payload.get("markers", []) if isinstance(payload, dict) else payload
            self._marker_rows = [
                {
                    "dictionary_name": str(item["dictionary_name"]),
                    "marker_id": int(item["marker_id"]),
                    "corners_world_m": [
                        [float(point[0]), float(point[1]), float(point[2])]
                        for point in item["corners_world_m"]
                    ],
                }
                for item in items
            ]
            world_frame = (
                str(payload.get("world_frame", "room-origin"))
                if isinstance(payload, dict)
                else "room-origin"
            )
            self.world_frame_input.setText(world_frame)
            self._refresh_marker_list()
            self.apply_marker_layout()
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            self.marker_status.setText(f"Marker layout import failed: {exc}")

    def export_marker_layout(self) -> None:
        if not self.apply_marker_layout():
            return
        destination, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export room marker layout",
            str(Path.home() / "vectra-room-markers.json"),
            "Room marker layouts (*.json)",
        )
        if not destination:
            return
        try:
            Path(destination).write_text(
                self._marker_layout_json() + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            self.marker_status.setText(f"Marker layout export failed: {exc}")
            return
        self.marker_status.setText(f"Exported room marker layout to {destination}.")

    def solve_extrinsics(self, observations: Any | None = None) -> bool:
        camera_id = self._active_camera_id
        if camera_id is None or self._latest_frame is None:
            self.marker_status.setText("Start the selected camera before solving its room pose.")
            return False
        intrinsics = self._services.intrinsics_drafts.get(camera_id)
        if intrinsics is None:
            self.marker_status.setText(
                f"Solve intrinsics for {camera_id} before solving its room pose."
            )
            return False
        if not self._services.marker_definitions:
            self.marker_status.setText("Load a room marker layout first.")
            return False
        try:
            if observations is None:
                observations = self._aruco_detector.detect(self._latest_frame.image)
            extrinsics = estimate_camera_extrinsics(
                camera_id,
                observations,
                self._services.marker_definitions,
                intrinsics,
            )
            self._services.save_extrinsics_draft(extrinsics)
        except Exception as exc:
            self.marker_status.setText(f"Room pose solve failed: {exc}")
            return False
        self.marker_status.setText(
            f"{camera_id}: camera position "
            f"{tuple(round(value, 3) for value in extrinsics.camera_position_world_m)} m · "
            f"RMS {extrinsics.reprojection_error_px:.3f} px · "
            f"markers {extrinsics.marker_ids}"
        )
        self._refresh_draft_status()
        return extrinsics.reprojection_error_px <= 5.0

    def create_profile(self) -> None:
        profile_id = self.profile_id_input.text().strip()
        world_frame = self.world_frame_input.text().strip()
        try:
            profile = self._services.create_calibration_profile(profile_id, world_frame)
        except Exception as exc:
            self.profile_status.setText(f"Could not build room profile: {exc}")
            return
        self.refresh_profiles()
        self.profile_select.setCurrentIndex(
            self.profile_select.findData(profile.profile_id)
        )
        self.profile_status.setText(
            f"Saved valid profile {profile.profile_id} for "
            f"{len(profile.calibrated_camera_ids)} cameras."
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

    def _refresh_draft_status(self) -> None:
        if not self._services.intrinsics_drafts:
            self.draft_status.setText("No intrinsic drafts saved yet.")
            return
        lines = [
            f"Intrinsics · {camera_id}: RMS {result.reprojection_error_px:.3f} px"
            for camera_id, result in sorted(self._services.intrinsics_drafts.items())
        ]
        lines.extend(
            f"Extrinsics · {camera_id}: RMS {result.reprojection_error_px:.3f} px"
            for camera_id, result in sorted(self._services.extrinsics_drafts.items())
        )
        self.draft_status.setText("Saved camera calibration drafts\n" + "\n".join(lines))

    def closeEvent(self, event: Any) -> None:
        self.stop_capture()
        self._camera_refresh_timer.stop()
        self._auto_capture_timer.stop()
        self._auto_extrinsics_timer.stop()
        super().closeEvent(event)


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


class PosePreviewWidget(QWidget):
    """Lightweight isometric preview of the current fused 3D joint positions."""

    CONNECTIONS = (
        ("left_shoulder", "right_shoulder"),
        ("left_shoulder", "left_elbow"),
        ("left_elbow", "left_wrist"),
        ("right_shoulder", "right_elbow"),
        ("right_elbow", "right_wrist"),
        ("left_shoulder", "left_hip"),
        ("right_shoulder", "right_hip"),
        ("left_hip", "right_hip"),
        ("left_hip", "left_knee"),
        ("left_knee", "left_ankle"),
        ("right_hip", "right_knee"),
        ("right_knee", "right_ankle"),
    )

    def __init__(self) -> None:
        super().__init__()
        self._pose: Pose3D | None = None
        self.setMinimumHeight(420)
        self.setObjectName("skeletonPreview")

    def set_pose(self, pose: Pose3D | None) -> None:
        self._pose = pose
        self.update()

    def paintEvent(self, event: object) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#10151d"))
        painter.setPen(QPen(QColor("#273342"), 1))
        for x in range(0, self.width(), 40):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 40):
            painter.drawLine(0, y, self.width(), y)

        if self._pose is None or not self._pose.keypoints:
            painter.setPen(QColor("#8b9bad"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "WAITING FOR A FRESH FUSED 3D POSE",
            )
            painter.end()
            return

        points = {item.name: item for item in self._pose.keypoints}
        projected = {
            name: (item.position.x - item.position.z * 0.35,
                   item.position.y + (item.position.x + item.position.z) * 0.15)
            for name, item in points.items()
        }
        min_x = min(point[0] for point in projected.values())
        max_x = max(point[0] for point in projected.values())
        min_y = min(point[1] for point in projected.values())
        max_y = max(point[1] for point in projected.values())
        span_x = max(max_x - min_x, 0.25)
        span_y = max(max_y - min_y, 0.5)
        scale = max(
            0.1,
            min((self.width() - 100) / span_x, (self.height() - 100) / span_y),
        )
        center_x = (min_x + max_x) / 2
        screen_points = {
            name: QPointF(
                self.width() / 2 + (point[0] - center_x) * scale,
                self.height() - 50 - (point[1] - min_y) * scale,
            )
            for name, point in projected.items()
        }

        painter.setPen(QPen(QColor("#25bce8"), 4))
        for first, second in self.CONNECTIONS:
            if first in screen_points and second in screen_points:
                painter.drawLine(screen_points[first], screen_points[second])

        for name, point in screen_points.items():
            confidence = points[name].confidence
            painter.setPen(QPen(QColor("#0b1118"), 1))
            painter.setBrush(QColor("#48d5a4" if confidence >= 0.65 else "#e3b45e"))
            painter.drawEllipse(point, 6, 6)

        painter.setPen(QColor("#dce7f2"))
        painter.drawText(
            16,
            26,
            f"FUSED POSE  ·  {len(points)} JOINTS  ·  QUALITY {self._pose.quality:.2f}",
        )
        painter.end()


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
        self.preview = PosePreviewWidget()
        layout.addWidget(self.preview)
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
        self.preview.set_pose(pose)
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
        self.headset_dictionary_input = QComboBox()
        self.headset_dictionary_input.addItems(("DICT_4X4_50", "DICT_6X6_250"))
        self.headset_dictionary_input.setCurrentText(
            services.headset_marker_config.dictionary_name
        )
        self.headset_marker_id_input = QSpinBox()
        self.headset_marker_id_input.setRange(0, 249)
        self.headset_marker_id_input.setValue(services.headset_marker_config.marker_id)
        self.headset_dictionary_input.currentTextChanged.connect(
            self._update_headset_marker_id_range
        )
        self._update_headset_marker_id_range()
        self.headset_marker_size_input = QDoubleSpinBox()
        self.headset_marker_size_input.setRange(20.0, 500.0)
        self.headset_marker_size_input.setDecimals(1)
        self.headset_marker_size_input.setSingleStep(1.0)
        self.headset_marker_size_input.setSuffix(" mm")
        self.headset_marker_size_input.setValue(
            services.headset_marker_config.marker_size_m * 1000
        )
        self.headset_offset_inputs: list[QDoubleSpinBox] = []
        offset_row = QHBoxLayout()
        for value in services.headset_marker_config.marker_to_head_offset_m:
            offset = QDoubleSpinBox()
            offset.setRange(-500.0, 500.0)
            offset.setDecimals(1)
            offset.setSingleStep(1.0)
            offset.setSuffix(" mm")
            offset.setValue(value * 1000)
            self.headset_offset_inputs.append(offset)
            offset_row.addWidget(offset)
        form.addRow("Marker → head center offset (X/Y/Z)", offset_row)
        form.addRow("Headset marker dictionary", self.headset_dictionary_input)
        form.addRow("Headset marker ID", self.headset_marker_id_input)
        form.addRow("Headset marker size", self.headset_marker_size_input)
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

    def _update_headset_marker_id_range(self) -> None:
        maximum = (
            49
            if self.headset_dictionary_input.currentText() == "DICT_4X4_50"
            else 249
        )
        self.headset_marker_id_input.setRange(0, maximum)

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
        marker_config = HeadsetMarkerConfig(
            dictionary_name=self.headset_dictionary_input.currentText(),
            marker_id=self.headset_marker_id_input.value(),
            marker_size_m=self.headset_marker_size_input.value() / 1000.0,
            marker_to_head_offset_m=(
                self.headset_offset_inputs[0].value() / 1000.0,
                self.headset_offset_inputs[1].value() / 1000.0,
                self.headset_offset_inputs[2].value() / 1000.0,
            ),
        )
        self._services.save_headset_marker_config(marker_config)
        self.settings_status.setText(
            f"Saved pose model path: {path or '(not configured)'} and headset marker settings."
        )
