from __future__ import annotations

from typing import Any

import pytest

from vectra.calibration.aruco import (
    ArucoMarkerDetector,
    ArucoUnavailableError,
    MultiDictionaryArucoDetector,
)


class FakeIds:
    def flatten(self) -> list[int]:
        return [17]


class FakeArucoDetector:
    def detectMarkers(self, image: Any) -> tuple[Any, Any, list[Any]]:
        corners = [[[0, 0], [10, 0], [10, 10], [0, 10]]]
        return [corners], FakeIds(), []


class FakeAruco:
    DICT_4X4_50 = 0
    DICT_6X6_250 = 1

    def getPredefinedDictionary(self, dictionary_id: int) -> int:
        return dictionary_id

    def DetectorParameters(self) -> object:
        return object()

    def ArucoDetector(self, dictionary: int, parameters: object) -> FakeArucoDetector:
        return FakeArucoDetector()


class FakeCV2:
    aruco = FakeAruco()


def test_aruco_detector_returns_marker_geometry() -> None:
    detector = ArucoMarkerDetector(cv2_module=FakeCV2())
    markers = detector.detect(image=object())

    assert len(markers) == 1
    assert markers[0].marker_id == 17
    assert markers[0].dictionary_name == "DICT_6X6_250"
    assert markers[0].center == (5.0, 5.0)
    assert markers[0].area_px == 100.0


def test_aruco_detector_rejects_unknown_dictionary() -> None:
    with pytest.raises(ValueError, match="Unsupported ArUco"):
        ArucoMarkerDetector("DICT_9X9_999")


def test_aruco_detector_reports_missing_contrib_module() -> None:
    class WithoutAruco:
        pass

    detector = ArucoMarkerDetector(cv2_module=WithoutAruco())
    with pytest.raises(ArucoUnavailableError, match="does not include"):
        detector.detect(image=object())


def test_multi_dictionary_detector_requires_at_least_one_dictionary() -> None:
    with pytest.raises(ValueError, match="At least one"):
        MultiDictionaryArucoDetector(())
