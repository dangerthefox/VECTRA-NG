from __future__ import annotations

import importlib.util
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from vectra.app.services import AppServices
from vectra.cameras import (
    AndroidCameraHub,
    CameraManager,
    OpenCVCameraSource,
    discover_local_cameras,
)
from vectra.cameras.base import CameraError, CameraUnavailableError
from vectra.ui.control_pages import (
    CalibrationPage,
    OutputPage,
    ProvidersPage,
    SettingsPage,
    TrackingPage,
)

APP_STYLE = """
QMainWindow, QWidget#root { background: #0b0e14; color: #e8edf5; }
QWidget { color: #e8edf5; font-family: Segoe UI, sans-serif; font-size: 10pt; }
QFrame#sidebar { background: #10151f; border-right: 1px solid #202938; }
QFrame#topbar, QFrame#panel { background: #121925; border: 1px solid #202c3d; border-radius: 12px; }
QLabel#brand { color: #f4f7fb; font-size: 17pt; font-weight: 700; letter-spacing: 2px; }
QLabel#muted { color: #8795a9; }
QLabel#pageTitle { font-size: 21pt; font-weight: 650; color: #f5f7fb; }
QLabel#metric { font-size: 23pt; font-weight: 700; color: #f4f7fb; }
QLabel#eyebrow { color: #8494aa; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }
QPushButton { background: #192333; border: 1px solid #2a384d; border-radius: 8px;
 padding: 9px 13px; color: #dce6f4; text-align: left; }
QPushButton:hover { background: #223148; border-color: #3b587c; }
QPushButton:checked { background: #183b52; border: 1px solid #2c8cb8; color: #7bd5ff; }
QPushButton#primary { background: #087eaa; border: 1px solid #159bc9;
 color: white; font-weight: 650; }
QPushButton#primary:hover { background: #0b91c2; }
QComboBox { background: #192333; border: 1px solid #2a384d; border-radius: 7px; padding: 8px; }
QComboBox QAbstractItemView { background: #192333; selection-background-color: #15506a; }
QLabel#preview { background: #070a0f; border: 1px dashed #34445b;
 border-radius: 10px; color: #718198; }
QFrame#statusDot { background: #d89a36; border-radius: 5px; }
"""

NAV_ITEMS = (
    ("Dashboard", "Overview"),
    ("Cameras", "Camera sources"),
    ("Calibration", "Room setup"),
    ("Tracking", "3D tracking"),
    ("Trackers", "Tracker layout"),
    ("Providers", "Tracking engines"),
    ("Output", "VR integrations"),
    ("Settings", "Preferences"),
)


def panel() -> QFrame:
    frame = QFrame()
    frame.setObjectName("panel")
    frame.setFrameShape(QFrame.Shape.NoFrame)
    return frame


def heading(title: str, subtitle: str) -> QVBoxLayout:
    layout = QVBoxLayout()
    title_label = QLabel(title)
    title_label.setObjectName("pageTitle")
    subtitle_label = QLabel(subtitle)
    subtitle_label.setObjectName("muted")
    layout.addWidget(title_label)
    layout.addWidget(subtitle_label)
    return layout


class CameraPage(QWidget):
    """Discover local and Android cameras and preview several feeds at once."""

    def __init__(
        self,
        camera_manager: CameraManager,
        android_hub: AndroidCameraHub,
        is_tracking_active: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__()
        self._manager = camera_manager
        self._android_hub = android_hub
        self._is_tracking_active = is_tracking_active or (lambda: False)
        self._active_camera_ids: list[str] = []
        self._preview_labels: dict[str, QLabel] = {}
        self._preview_tiles: dict[str, QFrame] = {}
        self._cv2: Any = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._read_frames)
        self._device_timer = QTimer(self)
        self._device_timer.setInterval(1000)
        self._device_timer.timeout.connect(self.refresh_camera_list)
        self._build_ui()
        self.refresh_camera_list()
        self._device_timer.start()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)
        root.addLayout(
            heading("Cameras", "Discover local cameras and connect Android phones over Wi-Fi.")
        )
        controls = QHBoxLayout()
        self.camera_select = QComboBox()
        scan = QPushButton("Scan cameras")
        scan.clicked.connect(self.scan_cameras)
        add = QPushButton("Add preview")
        add.setObjectName("primary")
        add.clicked.connect(self.start_preview)
        start_all = QPushButton("Start all")
        start_all.clicked.connect(self.start_all_previews)
        stop = QPushButton("Stop all")
        stop.clicked.connect(self.stop_preview)
        controls.addWidget(self.camera_select, 1)
        controls.addWidget(scan)
        controls.addWidget(add)
        controls.addWidget(start_all)
        controls.addWidget(stop)
        root.addLayout(controls)

        preview_panel = panel()
        self.preview_grid = QGridLayout(preview_panel)
        self.preview_grid.setSpacing(12)
        root.addWidget(preview_panel, 1)
        self.camera_status = QLabel(self._hub_status_text())
        self.camera_status.setObjectName("muted")
        root.addWidget(self.camera_status)

    def _hub_status_text(self) -> str:
        if self._android_hub.is_running:
            return (
                f"Android TCP hub listening on port {self._android_hub.bound_port}. "
                "Connect phones to this PC's LAN address."
            )
        return "Android camera hub is offline; check whether TCP port 8765 is available."

    def refresh_camera_list(self) -> None:
        selected_id = self.camera_select.currentData()
        self.camera_select.blockSignals(True)
        self.camera_select.clear()
        self.camera_select.addItem("Select a camera", None)
        for device in self._manager.devices:
            label = f"{device.name}  ·  {device.backend}"
            self.camera_select.addItem(label, device.device_id)
        selected_index = self.camera_select.findData(selected_id)
        if selected_index >= 0:
            self.camera_select.setCurrentIndex(selected_index)
        self.camera_select.blockSignals(False)

    def scan_cameras(self) -> None:
        if importlib.util.find_spec("cv2") is None:
            self.refresh_camera_list()
            self.camera_status.setText(
                'OpenCV is not installed. Run: python -m pip install -e ".[vision]"'
            )
            return
        self.stop_preview()
        import cv2  # type: ignore[import-not-found]

        self._cv2 = cv2
        registered = set(self._manager.camera_ids)
        local_devices = discover_local_cameras()
        for device in local_devices:
            if device.device_id not in registered:
                self._manager.register(OpenCVCameraSource(device))
        self.refresh_camera_list()
        android_count = sum(
            1 for device in self._manager.devices if device.backend == "android"
        )
        self.camera_status.setText(
            f"Found {len(local_devices)} local camera(s); "
            f"{android_count} Android phone(s) connected."
        )

    def start_preview(self) -> None:
        camera_id = self.camera_select.currentData()
        if not isinstance(camera_id, str) or not camera_id:
            self.camera_status.setText("Select a camera first.")
            return
        self._start_camera(camera_id)

    def start_all_previews(self) -> None:
        if not self._manager.camera_ids:
            self.camera_status.setText("No cameras are registered. Scan or connect a phone first.")
            return
        for camera_id in self._manager.camera_ids:
            self._start_camera(camera_id)

    def _start_camera(self, camera_id: str) -> None:
        if self._is_tracking_active():
            self.camera_status.setText(
                "Stop the active tracking provider before opening manual camera previews."
            )
            return
        if camera_id in self._active_camera_ids:
            return
        if self._cv2 is None:
            if importlib.util.find_spec("cv2") is None:
                self.camera_status.setText(
                    'OpenCV is required for preview. Run: python -m pip install -e ".[vision]"'
                )
                return
            import cv2  # type: ignore[import-not-found]

            self._cv2 = cv2
        try:
            self._manager.start(camera_id)
        except (CameraUnavailableError, KeyError) as exc:
            self.camera_status.setText(str(exc))
            return
        self._active_camera_ids.append(camera_id)
        self._add_preview_tile(camera_id)
        self._timer.start()
        self.camera_status.setText(
            f"Previewing {len(self._active_camera_ids)} camera(s)."
        )

    def _add_preview_tile(self, camera_id: str) -> None:
        tile = QFrame()
        tile.setObjectName("cameraTile")
        tile_layout = QVBoxLayout(tile)
        title = QLabel(camera_id)
        title.setObjectName("muted")
        preview = QLabel("Waiting for frames…")
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setMinimumSize(320, 180)
        preview.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        tile_layout.addWidget(title)
        tile_layout.addWidget(preview, 1)
        index = len(self._preview_tiles)
        self.preview_grid.addWidget(tile, index // 2, index % 2)
        self._preview_tiles[camera_id] = tile
        self._preview_labels[camera_id] = preview

    def _read_frames(self) -> None:
        if self._cv2 is None:
            return
        for camera_id in tuple(self._active_camera_ids):
            try:
                frame = self._manager.read(camera_id)
            except (CameraError, KeyError) as exc:
                self._active_camera_ids.remove(camera_id)
                label = self._preview_labels.get(camera_id)
                if label is not None:
                    label.setText(f"Camera error\n{exc}")
                tile = self._preview_tiles.pop(camera_id, None)
                self._preview_labels.pop(camera_id, None)
                if tile is not None:
                    tile.deleteLater()
                self.camera_status.setText(f"{camera_id}: {exc}")
                continue
            if frame is None:
                continue
            rgb = self._cv2.cvtColor(frame.image, self._cv2.COLOR_BGR2RGB)
            height, width, channels = rgb.shape
            image = QImage(
                rgb.data, width, height, channels * width, QImage.Format.Format_RGB888
            ).copy()
            label = self._preview_labels.get(camera_id)
            if label is None:
                continue
            pixmap = QPixmap.fromImage(image).scaled(
                label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            label.setPixmap(pixmap)
        if not self._active_camera_ids:
            self._timer.stop()

    def stop_preview(self) -> None:
        self._timer.stop()
        for camera_id in tuple(self._active_camera_ids):
            try:
                self._manager.stop(camera_id)
            except KeyError:
                pass
        self._active_camera_ids.clear()
        for tile in self._preview_tiles.values():
            tile.deleteLater()
        self._preview_tiles.clear()
        self._preview_labels.clear()
        self.camera_status.setText(self._hub_status_text())

    def closeEvent(self, event: Any) -> None:
        self.stop_preview()
        self._device_timer.stop()
        super().closeEvent(event)


class SkeletonView(QWidget):
    """Reference skeleton canvas; it never represents fabricated live tracking data."""

    def paintEvent(self, event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#090d14"))
        painter.setPen(QPen(QColor("#172333"), 1))
        step = 32
        for x in range(0, self.width(), step):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            painter.drawLine(0, y, self.width(), y)
        cx = self.width() / 2
        top = max(35, self.height() * 0.15)
        points = {
            "head": (cx, top),
            "neck": (cx, top + 34),
            "chest": (cx, top + 75),
            "hip": (cx, top + 150),
            "left_shoulder": (cx - 52, top + 55),
            "left_elbow": (cx - 82, top + 112),
            "left_hand": (cx - 92, top + 165),
            "right_shoulder": (cx + 52, top + 55),
            "right_elbow": (cx + 82, top + 112),
            "right_hand": (cx + 92, top + 165),
            "left_knee": (cx - 28, top + 225),
            "left_foot": (cx - 36, top + 295),
            "right_knee": (cx + 28, top + 225),
            "right_foot": (cx + 36, top + 295),
        }
        bones = (
            ("head", "neck"), ("neck", "chest"), ("chest", "hip"),
            ("neck", "left_shoulder"), ("left_shoulder", "left_elbow"),
            ("left_elbow", "left_hand"), ("neck", "right_shoulder"),
            ("right_shoulder", "right_elbow"), ("right_elbow", "right_hand"),
            ("hip", "left_knee"), ("left_knee", "left_foot"),
            ("hip", "right_knee"), ("right_knee", "right_foot"),
        )
        painter.setPen(QPen(QColor("#31516a"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for start, end in bones:
            painter.drawLine(
                int(points[start][0]),
                int(points[start][1]),
                int(points[end][0]),
                int(points[end][1]),
            )
        painter.setPen(Qt.PenStyle.NoPen)
        for point in points.values():
            painter.setBrush(QColor("#46bce8"))
            painter.drawEllipse(int(point[0] - 5), int(point[1] - 5), 10, 10)
        painter.setPen(QColor("#718198"))
        painter.drawText(16, self.height() - 16, "REFERENCE SKELETON · NO LIVE POSE")


class VectraMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VECTRA-NG | Motion Capture Studio")
        self.resize(1440, 900)
        self.setMinimumSize(1050, 680)
        self.setStyleSheet(APP_STYLE)
        self._nav_buttons: list[QPushButton] = []
        self._pages = QStackedWidget()
        self._dashboard_metric_labels: dict[str, QLabel] = {}
        self._dashboard_detail_labels: dict[str, QLabel] = {}
        self.services = AppServices()
        self.camera_manager = self.services.camera_manager
        self.android_hub = self.services.android_hub
        self.android_hub_error = self.services.android_hub_error
        self.camera_page = CameraPage(
            self.camera_manager,
            self.android_hub,
            lambda: self.services.active_provider_id is not None,
        )
        self._build_shell()
        self.navigate(0)

    def _build_shell(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(226)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 24, 16, 18)
        side.setSpacing(9)
        brand = QLabel("VECTRA")
        brand.setObjectName("brand")
        side.addWidget(brand)
        version = QLabel("MOTION CAPTURE STUDIO  ·  NG")
        version.setObjectName("muted")
        side.addWidget(version)
        side.addSpacing(24)
        for index, (name, description) in enumerate(NAV_ITEMS):
            button = QPushButton(f"  {name}")
            button.setCheckable(True)
            button.setToolTip(description)
            button.setMinimumHeight(42)
            button.clicked.connect(lambda checked=False, i=index: self.navigate(i))
            self._nav_buttons.append(button)
            side.addWidget(button)
        side.addStretch(1)
        status = QLabel(
            "●  CORE ONLINE\n"
            + ("●  ANDROID HUB ONLINE" if not self.android_hub_error else "○  ANDROID HUB OFFLINE")
        )
        status.setObjectName("muted")
        side.addWidget(status)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(22, 18, 22, 18)
        content_layout.setSpacing(14)
        topbar = QFrame()
        topbar.setObjectName("topbar")
        top_layout = QHBoxLayout(topbar)
        self.breadcrumb = QLabel("Dashboard")
        self.breadcrumb.setStyleSheet("font-size: 11pt; font-weight: 650;")
        system_state = QLabel("●  SYSTEM READY  ·  OUTPUT LOCKED")
        system_state.setStyleSheet("color: #e3b45e; font-weight: 650;")
        top_layout.addWidget(self.breadcrumb)
        top_layout.addStretch(1)
        top_layout.addWidget(system_state)
        content_layout.addWidget(topbar)
        self._pages.addWidget(self._dashboard_page())
        self._pages.addWidget(self.camera_page)
        self._pages.addWidget(CalibrationPage(self.services))
        self._pages.addWidget(TrackingPage(self.services))
        self._pages.addWidget(self._simple_page(
            "Trackers",
            "Tracker layout and assignment",
            (
                "Body joint positions are available. Anatomical constraints and "
                "IK are still in progress."
            ),
            (
                "Head alignment", "Chest and hip", "Left / right upper arms",
                "Left / right knees", "Left / right feet",
            ),
        ))
        self._pages.addWidget(ProvidersPage(self.services))
        self._pages.addWidget(OutputPage(self.services))
        self._pages.addWidget(SettingsPage(self.services))
        content_layout.addWidget(self._pages, 1)
        layout.addWidget(sidebar)
        layout.addWidget(content, 1)
        self.setCentralWidget(root)

    def _metric_card(self, label: str, value: str, detail: str) -> QFrame:
        card = panel()
        box = QVBoxLayout(card)
        eyebrow = QLabel(label.upper())
        eyebrow.setObjectName("eyebrow")
        metric = QLabel(value)
        metric.setObjectName("metric")
        sub = QLabel(detail)
        sub.setObjectName("muted")
        self._dashboard_metric_labels[label] = metric
        self._dashboard_detail_labels[label] = sub
        box.addWidget(eyebrow)
        box.addWidget(metric)
        box.addWidget(sub)
        return card

    def _dashboard_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 14, 8, 8)
        root.setSpacing(18)
        root.addLayout(heading("Studio overview", "Your tracking workspace at a glance."))
        metrics = QGridLayout()
        metrics.setSpacing(12)
        metrics.addWidget(self._metric_card("Camera sources", "0", "No active feeds"), 0, 0)
        metrics.addWidget(
            self._metric_card("Tracking rate", "— FPS", "Waiting for pose engine"), 0, 1
        )
        metrics.addWidget(self._metric_card("Tracked joints", "0", "No live 3D pose"), 0, 2)
        metrics.addWidget(self._metric_card("Output", "LOCKED", "Calibration required"), 0, 3)
        root.addLayout(metrics)
        row = QHBoxLayout()
        quick = panel()
        qbox = QVBoxLayout(quick)
        qbox.addWidget(QLabel("QUICK START"))
        qbox.addWidget(
            QLabel(
                "1. Connect your cameras\n2. Calibrate the room\n"
                "3. Verify synchronized observations\n4. Enable output after pose validation"
            )
        )
        camera_button = QPushButton("Open camera setup  →")
        camera_button.clicked.connect(lambda: self.navigate(1))
        camera_button.setObjectName("primary")
        qbox.addWidget(camera_button)
        qbox.addStretch(1)
        health = panel()
        hbox = QVBoxLayout(health)
        hbox.addWidget(QLabel("SYSTEM HEALTH"))
        for line in (
            "●  Application shell ready",
            "○  Native camera tracking not initialized",
            "○  Room calibration missing",
            "○  No fused 3D pose available",
            "●  Live-output safety gate enabled",
        ):
            label = QLabel(line)
            label.setObjectName("muted")
            hbox.addWidget(label)
        hbox.addStretch(1)
        row.addWidget(quick, 1)
        row.addWidget(health, 1)
        root.addLayout(row, 1)
        return page

    def _refresh_dashboard(self) -> None:
        devices = self.camera_manager.devices
        health = self.camera_manager.health()
        streaming = sum(1 for item in health if item.status.value == "streaming")
        fps_values = [item.fps for item in health if item.fps > 0]
        average_fps = sum(fps_values) / len(fps_values) if fps_values else 0.0
        pose = self.services.tracking_manager.latest_pose()
        output = self.services.output_controller

        self._dashboard_metric_labels["Camera sources"].setText(str(len(devices)))
        self._dashboard_detail_labels["Camera sources"].setText(
            f"{streaming} streaming · {len(devices)} registered"
        )
        self._dashboard_metric_labels["Tracking rate"].setText(
            f"{average_fps:.1f} FPS" if average_fps else "— FPS"
        )
        self._dashboard_detail_labels["Tracking rate"].setText("Average camera capture rate")
        self._dashboard_metric_labels["Tracked joints"].setText(
            str(len(pose.keypoints)) if pose is not None else "0"
        )
        self._dashboard_detail_labels["Tracked joints"].setText(
            f"Pose quality {pose.quality:.2f}" if pose is not None else "No fresh fused 3D pose"
        )
        self._dashboard_metric_labels["Output"].setText(
            "LIVE" if output is not None and output.is_running else "LOCKED"
        )
        if output is not None and output.last_error:
            output_detail = output.last_error
        elif output is not None and output.is_running:
            output_detail = "VRChat OSC active"
        else:
            output_detail = "Waiting for validated pose"
        self._dashboard_detail_labels["Output"].setText(output_detail)
        self.dashboard_status.setText(
            f"Active provider: {self.services.active_provider_id or 'none'} · "
            f"Android camera hub: {'online' if self.android_hub.is_running else 'offline'}"
        )

    def _calibration_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 14, 8, 8)
        root.addLayout(
            heading(
                "Room calibration",
                "Establish camera geometry before enabling spatial tracking.",
            )
        )
        for number, title, detail in (
            (
                "01", "Camera intrinsics",
                "Measure lens parameters and image geometry for each camera.",
            ),
            (
                "02", "Room reference markers",
                "Place and identify your printed ArUco reference markers.",
            ),
            (
                "03", "Camera extrinsics",
                "Solve each camera's position and orientation in one room coordinate system.",
            ),
            (
                "04", "Validation",
                "Check reprojection error, camera agreement, and calibration stability.",
            ),
        ):
            card = panel()
            line = QHBoxLayout(card)
            num = QLabel(number)
            num.setStyleSheet("font-size: 20pt; color: #46bce8; font-weight: 700;")
            text_box = QVBoxLayout()
            name = QLabel(title)
            name.setStyleSheet("font-weight: 650;")
            desc = QLabel(detail)
            desc.setObjectName("muted")
            text_box.addWidget(name)
            text_box.addWidget(desc)
            line.addWidget(num)
            line.addLayout(text_box, 1)
            state = QLabel("NOT STARTED")
            state.setStyleSheet("color: #e3b45e; font-weight: 650;")
            line.addWidget(state)
            root.addWidget(card)
        warning = QLabel(
            "Live output is locked. Calibration workflow UI is present; "
            "calibration solving is not implemented yet."
        )
        warning.setObjectName("muted")
        root.addWidget(warning)
        root.addStretch(1)
        return page

    def _tracking_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 14, 8, 8)
        root.addLayout(
            heading(
                "3D body tracking",
                "Fused skeletal pose visualization and tracking health.",
            )
        )
        view_panel = panel()
        box = QVBoxLayout(view_panel)
        view = SkeletonView()
        view.setMinimumHeight(430)
        box.addWidget(view)
        root.addWidget(view_panel, 1)
        status = QLabel(
            "WAITING FOR CALIBRATION · WAITING FOR SYNCHRONIZED CAMERA "
            "OBSERVATIONS · NO LIVE POSE"
        )
        status.setStyleSheet("color: #e3b45e; font-weight: 650;")
        root.addWidget(status)
        return page

    def _simple_page(
        self, title: str, subtitle: str, description: str, items: tuple[str, ...]
    ) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 14, 8, 8)
        root.addLayout(heading(title, subtitle))
        intro = panel()
        intro_layout = QVBoxLayout(intro)
        intro_layout.addWidget(QLabel(description))
        root.addWidget(intro)
        for item in items:
            card = panel()
            line = QHBoxLayout(card)
            label = QLabel(item)
            line.addWidget(label, 1)
            state = QLabel("PENDING")
            state.setObjectName("muted")
            line.addWidget(state)
            root.addWidget(card)
        root.addStretch(1)
        return page

    def navigate(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        self.breadcrumb.setText(NAV_ITEMS[index][0])
        for button_index, button in enumerate(self._nav_buttons):
            button.setChecked(button_index == index)
        if index != 1:
            self.camera_page.stop_preview()

    def closeEvent(self, event: Any) -> None:
        self.camera_page.stop_preview()
        if hasattr(self, "_dashboard_timer"):
            self._dashboard_timer.stop()
        self.services.close()
        super().closeEvent(event)
