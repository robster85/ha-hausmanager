"""Fixtures für Tests mit Home Assistant (pytest-homeassistant-custom-component)."""

from pathlib import Path

import pytest

import custom_components

# Das Test-Plugin bringt ein eigenes Paket `custom_components` mit. Unser
# Verzeichnis wird angehängt, damit Home Assistant die Integration findet.
_OURS = str(Path(__file__).parents[2] / "custom_components")
if _OURS not in custom_components.__path__:
    custom_components.__path__.append(_OURS)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield
