import pytest

from vectra.core.models import Pose3D
from vectra.providers.base import (
    ProviderCapabilities,
    ProviderState,
    ProviderStatus,
    ProviderUnavailableError,
    TrackingProvider,
)
from vectra.providers.manager import TrackingManager
from vectra.providers.registry import (
    ProviderAlreadyRegisteredError,
    ProviderRegistry,
)


class FakeProvider(TrackingProvider):
    def __init__(self, provider_id: str, *, can_start: bool = True) -> None:
        self._provider_id = provider_id
        self.can_start = can_start
        self.running = False
        self.starts = 0
        self.stops = 0

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(camera_tracking=True)

    def start(self) -> None:
        self.starts += 1
        if not self.can_start:
            raise ProviderUnavailableError("not available")
        self.running = True

    def stop(self) -> None:
        self.stops += 1
        self.running = False

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            state=ProviderState.RUNNING if self.running else ProviderState.STOPPED,
            installed=True,
            running=self.running,
        )

    def latest_pose(self) -> Pose3D | None:
        return None


def test_registry_rejects_duplicate_provider_ids():
    registry = ProviderRegistry()
    registry.register(FakeProvider("native"))
    with pytest.raises(ProviderAlreadyRegisteredError):
        registry.register(FakeProvider("NATIVE"))


def test_manager_activates_only_one_provider():
    registry = ProviderRegistry()
    native = FakeProvider("native")
    external = FakeProvider("driver4vr")
    registry.register(native)
    registry.register(external)
    manager = TrackingManager(registry)

    manager.activate("native")
    manager.activate("driver4vr")

    assert not native.running
    assert external.running
    assert native.stops == 1
    assert manager.active_provider_id == "driver4vr"


def test_manager_rolls_back_when_new_provider_fails():
    registry = ProviderRegistry()
    native = FakeProvider("native")
    broken = FakeProvider("broken", can_start=False)
    registry.register(native)
    registry.register(broken)
    manager = TrackingManager(registry)
    manager.activate("native")

    with pytest.raises(ProviderUnavailableError):
        manager.activate("broken")

    assert native.running
    assert manager.active_provider_id == "native"


def test_manager_deactivate_stops_active_provider():
    registry = ProviderRegistry()
    native = FakeProvider("native")
    registry.register(native)
    manager = TrackingManager(registry)
    manager.activate("native")
    manager.deactivate()

    assert not native.running
    assert manager.active_provider_id is None
