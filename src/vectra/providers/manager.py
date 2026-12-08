from __future__ import annotations

from vectra.core.models import Pose3D
from vectra.providers.base import (
    ProviderStatus,
    ProviderUnavailableError,
    TrackingProvider,
)
from vectra.providers.registry import ProviderRegistry


class TrackingManager:
    """Owns provider activation and prevents two providers being active together.

    Provider switching is transactional: the current provider is stopped first;
    if the requested provider cannot start, the previous provider is restarted.
    """

    def __init__(self, registry: ProviderRegistry) -> None:
        self._registry = registry
        self._active_provider_id: str | None = None

    @property
    def active_provider_id(self) -> str | None:
        return self._active_provider_id

    @property
    def active_provider(self) -> TrackingProvider | None:
        if self._active_provider_id is None:
            return None
        return self._registry.get(self._active_provider_id)

    def provider_statuses(self) -> dict[str, ProviderStatus]:
        return {provider.provider_id: provider.status() for provider in self._registry.all()}

    def activate(self, provider_id: str) -> ProviderStatus:
        target = self._registry.get(provider_id)
        if self._active_provider_id == target.provider_id:
            status = target.status()
            if status.running:
                return status

        previous = self.active_provider
        if previous is target:
            previous = None

        if previous is not None:
            previous.stop()
            self._active_provider_id = None

        try:
            target.start()
            status = target.status()
            if not status.running:
                raise ProviderUnavailableError(
                    f"Provider '{target.provider_id}' did not enter the running state: "
                    f"{status.detail or status.state.value}"
                )
        except Exception:
            if previous is not None:
                try:
                    previous.start()
                    if previous.status().running:
                        self._active_provider_id = previous.provider_id
                except Exception:
                    self._active_provider_id = None
            raise

        self._active_provider_id = target.provider_id
        return status

    def deactivate(self) -> None:
        provider = self.active_provider
        if provider is not None:
            provider.stop()
        self._active_provider_id = None

    def latest_pose(self) -> Pose3D | None:
        provider = self.active_provider
        if provider is None:
            return None
        return provider.latest_pose()
