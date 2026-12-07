"""Tracking-provider abstractions and orchestration for VECTRA-NG."""

from vectra.providers.base import (
    ProviderCapabilities,
    ProviderState,
    ProviderStatus,
    TrackingProvider,
)
from vectra.providers.manager import TrackingManager
from vectra.providers.native import (
    NativeTrackingEngine,
    NativeTrackingError,
    NativeTrackingProvider,
)
from vectra.providers.registry import ProviderRegistry

__all__ = [
    "NativeTrackingEngine",
    "NativeTrackingError",
    "NativeTrackingProvider",
    "ProviderCapabilities",
    "ProviderRegistry",
    "ProviderState",
    "ProviderStatus",
    "TrackingManager",
    "TrackingProvider",
]
