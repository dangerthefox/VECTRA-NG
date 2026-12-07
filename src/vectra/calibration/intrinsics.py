from __future__ import annotations

from typing import Any

from vectra.calibration.models import CalibrationError, CameraIntrinsics


class ChessboardCalibrator:
    """Collect chessboard views and solve a camera's intrinsic parameters."""

    def __init__(
        self,
        camera_id: str,
        *,
        columns: int = 9,
        rows: int = 6,
        square_size_m: float = 0.024,
        minimum_views: int = 8,
        min_corner_shift_px: float = 0.0,
        cv2_module: Any | None = None,
        numpy_module: Any | None = None,
    ) -> None:
        if not camera_id.strip():
            raise ValueError("Camera ID cannot be empty.")
        if columns < 2 or rows < 2:
            raise ValueError("Chessboard dimensions must be at least 2 by 2.")
        if square_size_m <= 0:
            raise ValueError("Chessboard square size must be positive.")
        if minimum_views < 3:
            raise ValueError("At least 3 calibration views are required.")
        if min_corner_shift_px < 0:
            raise ValueError("Minimum corner shift cannot be negative.")
        self.camera_id = camera_id
        self.pattern_size = (columns, rows)
        self.square_size_m = square_size_m
        self.minimum_views = minimum_views
        self.min_corner_shift_px = min_corner_shift_px
        self._cv2 = cv2_module
        self._numpy = numpy_module
        self._object_points: list[Any] = []
        self._image_points: list[Any] = []

    @property
    def sample_count(self) -> int:
        return len(self._object_points)

    def _get_modules(self) -> tuple[Any, Any]:
        if self._cv2 is None:
            try:
                import cv2  # type: ignore[import-not-found]
            except ImportError as exc:
                raise CalibrationError("OpenCV is required for chessboard calibration.") from exc
            self._cv2 = cv2
        if self._numpy is None:
            try:
                import numpy as np
            except ImportError as exc:
                raise CalibrationError("NumPy is required for chessboard calibration.") from exc
            self._numpy = np
        return self._cv2, self._numpy

    def add_frame(self, image: Any) -> bool:
        if image is None:
            raise ValueError("Calibration frame cannot be empty.")
        cv2, np = self._get_modules()
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found, corners = cv2.findChessboardCorners(gray, self.pattern_size)
        if not found or corners is None:
            return False
        criteria = (
            cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
            30,
            0.001,
        )
        refined = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
        if self.min_corner_shift_px and self._image_points:
            previous = self._image_points[-1].reshape(-1, 2)
            current = refined.reshape(-1, 2)
            mean_shift = float(np.linalg.norm(current - previous, axis=1).mean())
            if mean_shift < self.min_corner_shift_px:
                return False
        object_grid = np.zeros(
            (self.pattern_size[0] * self.pattern_size[1], 3),
            dtype=np.float32,
        )
        object_grid[:, :2] = np.mgrid[
            0 : self.pattern_size[0], 0 : self.pattern_size[1]
        ].T.reshape(-1, 2) * self.square_size_m
        self._object_points.append(object_grid)
        self._image_points.append(refined)
        return True

    def calibrate(self, image_width: int, image_height: int) -> CameraIntrinsics:
        if image_width <= 0 or image_height <= 0:
            raise ValueError("Image dimensions must be positive.")
        if self.sample_count < self.minimum_views:
            raise CalibrationError(
                f"Need {self.minimum_views} valid chessboard views; "
                f"only {self.sample_count} have been collected."
            )
        cv2, _np = self._get_modules()
        rms, matrix, distortion, _rotations, _translations = cv2.calibrateCamera(
            self._object_points,
            self._image_points,
            (image_width, image_height),
            None,
            None,
        )
        return CameraIntrinsics(
            camera_id=self.camera_id,
            image_width=image_width,
            image_height=image_height,
            camera_matrix=tuple(float(value) for value in matrix.reshape(-1)),
            distortion_coefficients=tuple(
                float(value) for value in distortion.reshape(-1)
            ),
            reprojection_error_px=float(rms),
        )

    def reset(self) -> None:
        self._object_points.clear()
        self._image_points.clear()
