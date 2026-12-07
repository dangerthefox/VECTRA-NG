from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from vectra.core.interfaces import VideoFrame


@dataclass(frozen=True, slots=True)
class SynchronizedFrames:
    frames: tuple[VideoFrame, ...]
    timestamp_ns: int
    skew_ns: int


class FrameSynchronizer:
    """Groups the newest frame from each camera within a bounded time skew.

    Input timestamps must already share the same monotonic clock domain. A
    transport adapter (not this class) is responsible for converting remote
    device timestamps into host-monotonic timestamps.
    """

    def __init__(self, camera_ids: tuple[str, ...], *, tolerance_ns: int = 25_000_000,
                 queue_size: int = 8) -> None:
        if len(camera_ids) < 2 or len(set(camera_ids)) != len(camera_ids):
            raise ValueError("At least two unique camera IDs are required.")
        if tolerance_ns <= 0 or queue_size < 1:
            raise ValueError("Tolerance and queue size must be positive.")
        self.camera_ids = camera_ids
        self.tolerance_ns = tolerance_ns
        self._queues = {camera_id: deque(maxlen=queue_size) for camera_id in camera_ids}

    def push(self, frame: VideoFrame) -> None:
        if frame.camera_id not in self._queues:
            raise KeyError(f"Unexpected camera {frame.camera_id!r}.")
        queue = self._queues[frame.camera_id]
        if queue and frame.timestamp_ns < queue[-1].timestamp_ns:
            raise ValueError("Frames must arrive in non-decreasing timestamp order per camera.")
        queue.append(frame)

    def pop_group(self) -> SynchronizedFrames | None:
        if any(not queue for queue in self._queues.values()):
            return None
        # Align to the newest frame on the slowest/latest camera; choose the
        # closest available frame from every other bounded queue.
        target = max(queue[-1].timestamp_ns for queue in self._queues.values())
        selected: list[VideoFrame] = []
        for queue in self._queues.values():
            candidates = [frame for frame in queue if frame.timestamp_ns <= target]
            if not candidates:
                return None
            selected.append(min(candidates, key=lambda frame: abs(target - frame.timestamp_ns)))
        stamps = [frame.timestamp_ns for frame in selected]
        skew = max(stamps) - min(stamps)
        if skew > self.tolerance_ns:
            # Discard frames that can no longer match the current target.
            cutoff = target - self.tolerance_ns
            for queue in self._queues.values():
                while queue and queue[0].timestamp_ns < cutoff:
                    queue.popleft()
            return None
        for camera_id, frame in zip(self._queues, selected):
            queue = self._queues[camera_id]
            while queue and queue[0].timestamp_ns <= frame.timestamp_ns:
                queue.popleft()
        return SynchronizedFrames(tuple(selected), sum(stamps) // len(stamps), skew)
