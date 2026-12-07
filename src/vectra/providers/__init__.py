"""Tracking-provider abstractions and orchestration for VECTRA-NG."""

from vectra.providers.base import (
    ProviderCapabilities,
    ProviderState,
    ProviderStatus,
    TrackingProvider,
)
from vectra.providers.driver4vr.adapter import Driver4VRAdapter
from vectra.providers.manager import TrackingManager
from vectra.providers.native import (
    NativeTrackingEngine,
    NativeTrackingError,
    NativeTrackingProvider,
)
from vectra.providers.registry import (
    ProviderAlreadyRegisteredError,
    ProviderNotFoundError,
    ProviderRegistry,
)

__all__ = [
    "Driver4VRAdapter",
    "NativeTrackingEngine",
    "NativeTrackingError",
    "NativeTrackingProvider",
    "ProviderAlreadyRegisteredError",
    "ProviderCapabilities",
    "ProviderNotFoundError",
    "ProviderRegistry",
    "ProviderState",
    "ProviderStatus",
    "TrackingManager",
    "TrackingProvider",
]
