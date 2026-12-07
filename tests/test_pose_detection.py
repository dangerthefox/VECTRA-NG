from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from vectra.tracking.pose_detection import (
    PoseModelUnavailableError,
    YoloPoseDetector,
)


class FakePoseModel:
    def __init__(self, results: list[Any]) -> None:
        self.results = results

    def __call__(self, image: Any, *, verbose: bool) -> list[Any]:
        return self.results


def test_pose_detector_maps_coco_keypoints() -> None:
    pose = SimpleNamespace(
        xy=[[[10.0, 20.0], [30.0, 40.0]]],
        conf=[[0.9, 0.8]],
    )
    model = FakePoseModel([SimpleNamespace(keypoints=pose)])
    people = YoloPoseDetector(model=model).detect(image=object())

    assert len(people) == 1
    assert people[0].keypoints[0].name == "nose"
    assert people[0].keypoints[0].position.x == 10.0
    assert people[0].keypoints[1].name == "left_eye"
    assert people[0].confidence == pytest.approx(0.85)


def test_pose_detector_skips_results_without_keypoints() -> None:
    model = FakePoseModel([SimpleNamespace(keypoints=None)])
    assert YoloPoseDetector(model=model).detect(image=object()) == ()


def test_pose_detector_requires_a_local_model_path() -> None:
    with pytest.raises(PoseModelUnavailableError, match="local YOLO pose weights"):
        YoloPoseDetector().detect(image=object())


def test_pose_detector_rejects_missing_image() -> None:
    with pytest.raises(ValueError, match="requires an image"):
        YoloPoseDetector(model=FakePoseModel([])).detect(image=None)


def test_pose_detector_keeps_multiple_people_separate() -> None:
    pose = SimpleNamespace(
        xy=[
            [[10.0, 20.0]],
            [[50.0, 60.0]],
        ],
        conf=[[0.9], [0.7]],
    )
    model = FakePoseModel([SimpleNamespace(keypoints=pose)])
    people = YoloPoseDetector(model=model).detect(image=object())

    assert len(people) == 2
    assert people[0].keypoints[0].position.x == 10.0
    assert people[1].keypoints[0].position.x == 50.0
