from pathlib import Path

import pytest

from vectra.providers.base import ProviderState, ProviderUnavailableError
from vectra.providers.driver4vr.adapter import Driver4VRAdapter


class FakeDiscovery:
    def __init__(self, path: Path | None) -> None:
        self.path = path

    def find_executable(self) -> Path | None:
        return self.path


class FakeProcessController:
    def __init__(self, running: bool = False) -> None:
        self.running = running
        self.launched = 0
        self.stopped = 0

    def is_running(self, executable: Path | None) -> bool:
        return self.running

    def launch(self, executable: Path) -> None:
        self.launched += 1
        self.running = True

    def stop_owned(self) -> None:
        self.stopped += 1
        self.running = False


def test_driver4vr_reports_missing_installation():
    adapter = Driver4VRAdapter(
        discovery=FakeDiscovery(None),
        process_controller=FakeProcessController(),
    )
    assert adapter.status().state is ProviderState.UNAVAILABLE
    with pytest.raises(ProviderUnavailableError):
        adapter.start()


def test_driver4vr_does_not_launch_without_explicit_opt_in():
    executable = Path("C:/Program Files/Driver4VR/Driver4VR.exe")
    process = FakeProcessController()
    adapter = Driver4VRAdapter(
        auto_launch=False,
        discovery=FakeDiscovery(executable),
        process_controller=process,
    )
    with pytest.raises(ProviderUnavailableError):
        adapter.start()
    assert process.launched == 0


def test_driver4vr_auto_launch_is_explicit_and_pose_bridge_is_not_faked():
    executable = Path("C:/Program Files/Driver4VR/Driver4VR.exe")
    process = FakeProcessController()
    adapter = Driver4VRAdapter(
        auto_launch=True,
        discovery=FakeDiscovery(executable),
        process_controller=process,
    )
    adapter.start()

    status = adapter.status()
    assert status.state is ProviderState.RUNNING
    assert status.pose_feed_connected is False
    assert adapter.latest_pose() is None
    assert process.launched == 1
