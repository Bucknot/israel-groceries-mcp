"""Pluggable supermarket chain adapters."""

from .base import GroceryProvider
from .noy_hasade import NoyHasadeProvider
from .rami_levy import RamiLevyProvider
from .registry import ProviderRegistry
from .rexail import AdonLeonProvider, FreshukProvider, RexailProvider
from .shufersal import ShufersalProvider
from .supermcp import CarrefourProvider, HaziHinamProvider, SuperMcpChainProvider
from .tiv_taam import (
    FreshmarketProvider,
    SpingoRetailProvider,
    SuperYudaProvider,
    TivTaamProvider,
)
from .victory import VictoryProvider
from .wolt_market import WoltMarketProvider
from .woo_produce import (
    CarmellaProvider,
    MeshekMellerProvider,
    ShookitProvider,
    TzahileProvider,
    WooProduceProvider,
)
from .yochananof import YochananofProvider

__all__ = [
    "AdonLeonProvider",
    "CarmellaProvider",
    "CarrefourProvider",
    "FreshmarketProvider",
    "FreshukProvider",
    "GroceryProvider",
    "HaziHinamProvider",
    "MeshekMellerProvider",
    "NoyHasadeProvider",
    "ProviderRegistry",
    "RamiLevyProvider",
    "RexailProvider",
    "ShookitProvider",
    "ShufersalProvider",
    "SpingoRetailProvider",
    "SuperMcpChainProvider",
    "SuperYudaProvider",
    "TivTaamProvider",
    "TzahileProvider",
    "VictoryProvider",
    "WoltMarketProvider",
    "WooProduceProvider",
    "YochananofProvider",
]
