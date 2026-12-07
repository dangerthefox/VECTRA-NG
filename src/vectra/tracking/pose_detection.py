from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vectra.core.models import Keypoint2D, Vec2


class PoseModelUnavailableError(RuntimeError):
    """Raised when the optional pose model cannot be loaded."""


@dataclass(frozen=True, slots=True)
class DetectedPerson:
    person_index: int
    keypoints: tuple[Keypoint2D, ...]
    confidence: float


class YoloPoseDetector:
    """2D human pose detector using a locally supplied Ultralytics pose model."""

    KEYPOINT_NAMES = (
        "nose",
        "left_eye",
        "right_eye",
        "left_ear",
        "right_ear",
        "left_shoulder",
        "right_shoulder",
        "left_elbow",
        "right_elbow",
        "left_wrist",
        "right_wrist",
        "left_hip",
        "right_hip",
        "left_knee",
        "right_knee",
        "left_ankle",
        "right_ankle",
    )

    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        model: Any | None = None,
    ) -> None:
        self.model_path = Path(model_path) if model_path is not None else None
        self._model = model

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        if self.model_path is None or not self.model_path.is_file():
            raise PoseModelUnavailableError(
                "Select a local YOLO pose weights file before starting body detection."
            )
        try:
            from ultralytics import YOLO  # type: ignore[import-not-found]
        except ImportError as exc:
            raise PoseModelUnavailableError(
                "Install the optional vision dependencies to enable body detection."
            ) from exc
        self._model = YOLO(str(self.model_path))
        return self._model

    def prepare(self) -> None:
        """Load and validate the configured model before starting a tracking session."""
        self._get_model()

    @staticmethod
    def _as_list(value: Any) -> Any:
        if hasattr(value, "cpu"):
            value = value.cpu()
        if hasattr(value, "numpy"):
            value = value.numpy()
        if hasattr(value, "tolist"):
            value = value.tolist()
        return value

    def detect(self, image: Any) -> tuple[DetectedPerson, ...]:
        if image is None:
            raise ValueError("Pose detection requires an image.")
        results = self._get_model()(image, verbose=False)
        people: list[DetectedPerson] = []
        for result in results:
            pose = getattr(result, "keypoints", None)
            if pose is None:
                continue
            coordinates = self._as_list(getattr(pose, "xy", None))
            if coordinates is None:
                continue
            confidences = self._as_list(getattr(pose, "conf", None))
            for person_index, person_coordinates in enumerate(coordinates):
                person_confidences = (
                    confidences[person_index]
                    if confidences is not None and person_index < len(confidences)
                    else None
                )
                keypoints: list[Keypoint2D] = []
                for index, point in enumerate(person_coordinates):
                    if index >= len(self.KEYPOINT_NAMES) or len(point) < 2:
                        continue
                    confidence = (
                        float(person_confidences[index])
                        if person_confidences is not None
                        and index < len(person_confidences)
                        else 1.0
                    )
                    keypoints.append(
                        Keypoint2D(
                            name=self.KEYPOINT_NAMES[index],
                            position=Vec2(float(point[0]), float(point[1])),
                            confidence=confidence,
                        )
                    )
                if keypoints:
                    people.append(
                        DetectedPerson(
                            person_index=person_index,
                            keypoints=tuple(keypoints),
                            confidence=sum(point.confidence for point in keypoints)
                            / len(keypoints),
                        )
                    )
        return tuple(people)
