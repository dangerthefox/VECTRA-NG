from __future__ import annotations

from collections.abc import Iterator
from threading import RLock

from vectra.providers.base import TrackingProvider


class ProviderAlreadyRegisteredError(ValueError):
    pass


class ProviderNotFoundError(LookupError):
    pass


class ProviderRegistry:
    """Thread-safe registry of configured tracking providers."""

    def __init__(self) -> None:
        self._providers: dict[str, TrackingProvider] = {}
        self._lock = RLock()

    def register(self, provider: TrackingProvider) -> None:
        key = provider.provider_id.strip().lower()
        if not key:
            raise ValueError("Provider ID cannot be empty.")
        with self._lock:
            if key in self._providers:
                raise ProviderAlreadyRegisteredError(
                    f"Provider '{key}' is already registered."
                )
            self._providers[key] = provider

    def unregister(self, provider_id: str) -> TrackingProvider:
        key = provider_id.strip().lower()
        with self._lock:
            try:
                return self._providers.pop(key)
            except KeyError as exc:
                raise ProviderNotFoundError(f"Unknown tracking provider: {key}") from exc

    def get(self, provider_id: str) -> TrackingProvider:
        key = provider_id.strip().lower()
        with self._lock:
            try:
                return self._providers[key]
            except KeyError as exc:
                raise ProviderNotFoundError(f"Unknown tracking provider: {key}") from exc

    def all(self) -> tuple[TrackingProvider, ...]:
        with self._lock:
            return tuple(self._providers.values())

    def __iter__(self) -> Iterator[TrackingProvider]:
        return iter(self.all())
