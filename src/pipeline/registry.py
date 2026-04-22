from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.connectors.base import BaseConnector

_REGISTRY: dict[str, str] = {
    # source_name -> dotted import path
    "agmarknet":        "src.connectors.agmarknet.AgMarkNetConnector",
    "imd_weather":      "src.connectors.imd_weather.IMDWeatherConnector",
    "data_gov_history": "src.connectors.data_gov_history.DataGovHistoryConnector",
    "maha_schemes":     "src.connectors.maha_schemes.MahaSchemesConnector",
    "pop_icar":         "src.connectors.pop_icar.PopIcarConnector",
}


def get_connector(source_name: str) -> type[BaseConnector]:
    """Return the connector class for source_name. Raises KeyError if unknown."""
    dotted = _REGISTRY[source_name]
    module_path, class_name = dotted.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def registered_sources() -> list[str]:
    return list(_REGISTRY.keys())
