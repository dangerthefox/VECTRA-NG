import pytest

from vectra.core.interfaces import VideoFrame
from vectra.sync.synchronizer import FrameSynchronizer


def frame(camera_id, timestamp):
    return VideoFrame(camera_id, timestamp, 640, 480, b"frame")


def test_groups_frames_within_tolerance():
    sync = FrameSynchronizer(("a", "b"), tolerance_ns=10)
    sync.push(frame("a", 100))
    sync.push(frame("b", 106))
    group = sync.pop_group()
    assert group is not None
    assert group.skew_ns == 6
    assert {item.camera_id for item in group.frames} == {"a", "b"}


def test_rejects_frames_outside_tolerance():
    sync = FrameSynchronizer(("a", "b"), tolerance_ns=5)
    sync.push(frame("a", 100))
    sync.push(frame("b", 120))
    assert sync.pop_group() is None


def test_rejects_out_of_order_frames():
    sync = FrameSynchronizer(("a", "b"))
    sync.push(frame("a", 10))
    with pytest.raises(ValueError):
        sync.push(frame("a", 9))
