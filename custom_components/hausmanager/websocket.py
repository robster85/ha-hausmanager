"""Websocket-Befehle für die Dashboard-Karte.

Die Karte abonniert die Anzeigedaten und bekommt nach jeder Änderung den neuen
Stand. Abhaken läuft ebenfalls hierüber, damit die Karte die Effekte (Stern,
Bonusstern, Edelstein, Level) direkt als Antwort bekommt. Die Vorlieben holt
die Karte nur, wenn die Bewertungsrunde offen ist. Alle Befehle stehen
jedem angemeldeten Benutzer offen, auch ohne Adminrechte.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_BOARD
from .manager import HausmanagerError, HausmanagerManager


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_board_subscribe)
    websocket_api.async_register_command(hass, ws_complete)
    websocket_api.async_register_command(hass, ws_preferences)


# Schon während der Einrichtung, damit das Signal am Ende von async_setup_entry den Stand liefert
_READY = (ConfigEntryState.LOADED, ConfigEntryState.SETUP_IN_PROGRESS)


def _loaded_manager(hass: HomeAssistant) -> HausmanagerManager | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        manager = getattr(entry, "runtime_data", None)
        if entry.state in _READY and isinstance(manager, HausmanagerManager):
            return manager
    return None


def _board(hass: HomeAssistant) -> dict[str, Any]:
    manager = _loaded_manager(hass)
    return manager.board() if manager else {"loaded": False}


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/board/subscribe"})
@callback
def ws_board_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Anzeigedaten jetzt und nach jeder Änderung schicken."""

    @callback
    def send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _board(hass)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_BOARD, send)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/complete",
        vol.Required("occurrence_id"): str,
        vol.Optional("person"): vol.Any(None, str),
    }
)
@websocket_api.async_response
async def ws_complete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Abhaken und die Effekte zurückgeben."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        effects = await manager.async_complete(msg["occurrence_id"], msg.get("person"))
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], effects)


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/preferences"})
@callback
def ws_preferences(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Für die Bewertungsrunde: pro Person die Aufgaben, bei denen eine Vorliebe zählt."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    connection.send_result(msg["id"], {"persons": manager.preferences()})
