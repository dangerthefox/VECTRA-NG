from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from vectra.calibration.intrinsics import ChessboardCalibrator
from vectra.calibration.models import CalibrationError


class FakeCV2:
    COLOR_BGR2GRAY = 1
    TERM_CRITERIA_EPS = 2
    TERM_CRITERIA_MAX_ITER = 4

    def cvtColor(self, image: Any, code: int) -> Any:
        return image

    def findChessboardCorners(
        self, gray: Any, pattern_size: tuple[int, int]
    ) -> tuple[bool, Any]:
        return True, np.zeros((pattern_size[0] * pattern_size[1], 1, 2))

    def cornerSubPix(
        self, gray: Any, corners: Any, window: Any, zero_zone: Any, criteria: Any
    ) -> Any:
        return corners

    def calibrateCamera(
        self, object_points: Any, image_points: Any, image_size: Any, matrix: Any, distortion: Any
    ) -> tuple[Any, Any, Any, list[Any], list[Any]]:
        return (
            0.25,
            np.eye(3),
            np.zeros((1, 5)),
            [],
            [],
        )


def test_chessboard_calibrator_collects_views_and_solves_intrinsics() -> None:
    calibrator = ChessboardCalibrator(
        "cam-a",
        columns=3,
        rows=3,
        square_size_m=0.03,
        minimum_views=3,
        cv2_module=FakeCV2(),
        numpy_module=np,
    )
    for _ in range(3):
        assert calibrator.add_frame(image=object())

    intrinsics = calibrator.calibrate(1280, 720)

    assert calibrator.sample_count == 3
    assert intrinsics.camera_id == "cam-a"
    assert intrinsics.image_width == 1280
    assert intrinsics.reprojection_error_px == 0.25


def test_chessboard_calibrator_requires_minimum_views() -> None:
    calibrator = ChessboardCalibrator("cam-a", minimum_views=8)

    with pytest.raises(CalibrationError, match="Need 8"):
        calibrator.calibrate(1280, 720)


def test_chessboard_calibrator_ignores_frames_without_board() -> None:
    class NoBoardCV2(FakeCV2):
        def findChessboardCorners(
            self, gray: Any, pattern_size: tuple[int, int]
        ) -> tuple[bool, None]:
            return False, None

    calibrator = ChessboardCalibrator(
        "cam-a",
        minimum_views=3,
        cv2_module=NoBoardCV2(),
        numpy_module=np,
    )

    assert not calibrator.add_frame(image=object())
    assert calibrator.sample_count == 0
