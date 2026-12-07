from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ArucoUnavailableError(RuntimeError):
    """Raised when OpenCV contrib ArUco support is unavailable."""


@dataclass(frozen=True, slots=True)
class MarkerObservation:
    marker_id: int
    dictionary_name: str
    corners: tuple[tuple[float, float], ...]
    center: tuple[float, float]
    area_px: float


class ArucoMarkerDetector:
    """Detects ArUco markers from a configured OpenCV dictionary."""

    SUPPORTED_DICTIONARIES = (
        "DICT_4X4_50",
        "DICT_4X4_100",
        "DICT_4X4_250",
        "DICT_5X5_100",
        "DICT_6X6_100",
        "DICT_6X6_250",
        "DICT_6X6_1000",
        "DICT_7X7_250",
    )

    def __init__(
        self,
        dictionary_name: str = "DICT_6X6_250",
        *,
        cv2_module: Any | None = None,
    ) -> None:
        if dictionary_name not in self.SUPPORTED_DICTIONARIES:
            raise ValueError(f"Unsupported ArUco dictionary: {dictionary_name}")
        self.dictionary_name = dictionary_name
        self._cv2 = cv2_module
        self._detector: Any = None

    def _get_detector(self) -> Any:
        if self._detector is not None:
            return self._detector
        if self._cv2 is None:
            try:
                import cv2  # type: ignore[import-not-found]
            except ImportError as exc:
                raise ArucoUnavailableError(
                    "OpenCV contrib is required for ArUco marker detection."
                ) from exc
            self._cv2 = cv2
        aruco = getattr(self._cv2, "aruco", None)
        if aruco is None:
            raise ArucoUnavailableError(
                "This OpenCV build does not include the ArUco module. "
                "Install opencv-contrib-python."
            )
        dictionary_id = getattr(aruco, self.dictionary_name, None)
        if dictionary_id is None:
            raise ArucoUnavailableError(
                f"OpenCV does not provide dictionary {self.dictionary_name}."
            )
        dictionary = aruco.getPredefinedDictionary(dictionary_id)
        parameters = aruco.DetectorParameters()
        self._detector = aruco.ArucoDetector(dictionary, parameters)
        return self._detector

    def detect(self, image: Any) -> tuple[MarkerObservation, ...]:
        if image is None:
            raise ValueError("Aruco detector requires an image.")
        corners, marker_ids, _rejected = self._get_detector().detectMarkers(image)
        if marker_ids is None:
            return ()
        ids = marker_ids.flatten()
        observations: list[MarkerObservation] = []
        for index, marker_id in enumerate(ids):
            points = tuple(
                (float(point[0]), float(point[1]))
                for point in corners[index][0]
            )
            if len(points) != 4:
                continue
            center = (
                sum(point[0] for point in points) / 4,
                sum(point[1] for point in points) / 4,
            )
            area = self._polygon_area(points)
            observations.append(
                MarkerObservation(
                    marker_id=int(marker_id),
                    dictionary_name=self.dictionary_name,
                    corners=points,
                    center=center,
                    area_px=area,
                )
            )
        return tuple(observations)

    @staticmethod
    def _polygon_area(points: tuple[tuple[float, float], ...]) -> float:
        total = 0.0
        for index, (x1, y1) in enumerate(points):
            x2, y2 = points[(index + 1) % len(points)]
            total += x1 * y2 - x2 * y1
        return abs(total) / 2


class MultiDictionaryArucoDetector:
    """Runs multiple dictionaries so headset and room markers can coexist."""

    def __init__(
        self,
        dictionary_names: tuple[str, ...] = ("DICT_4X4_50", "DICT_6X6_250"),
    ) -> None:
        if not dictionary_names:
            raise ValueError("At least one ArUco dictionary is required.")
        self._detectors = tuple(
            ArucoMarkerDetector(name) for name in dictionary_names
        )

    def detect(self, image: Any) -> tuple[MarkerObservation, ...]:
        observations: list[MarkerObservation] = []
        for detector in self._detectors:
            observations.extend(detector.detect(image))
        return tuple(observations)
