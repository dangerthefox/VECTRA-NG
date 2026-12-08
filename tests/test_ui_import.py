from __future__ import annotations

from vectra.ui.main_window import CameraPage, SkeletonView, VectraMainWindow


def test_desktop_ui_components_are_importable() -> None:
    assert CameraPage.__name__ == "CameraPage"
    assert SkeletonView.__name__ == "SkeletonView"
    assert VectraMainWindow.__name__ == "VectraMainWindow"
