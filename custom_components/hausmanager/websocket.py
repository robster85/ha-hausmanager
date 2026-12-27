"""Websocket-Befehle für die Dashboard-Karte.

Die Karte abonniert die Anzeigedaten und bekommt nach jeder Änderung den neuen
Stand. Abhaken und der Zeitaufwand eines Termins laufen ebenfalls hierüber, damit die Karte die Effekte (Stern,
Bonusstern, Edelstein, Level) direkt als Antwort bekommt. Die Vorlieben holt
die Karte nur, wenn die Bewertungsrunde offen ist, die Profile nur, solange
ein Profil offen ist. Im Profil lassen sich Anzeigename und Farbe ändern.
Diese Befehle stehen jedem angemeldeten Benutzer offen, auch ohne Adminrechte.

Die Pflege-Ansicht (Katalog lesen, Aufgaben anlegen, ändern, löschen) ist für
Admins und für die Benutzer, die unter „Konfigurieren“ dafür freigegeben sind.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import CONF_MAINTAIN_USERS, DOMAIN, SIGNAL_BOARD
from .manager import HausmanagerError, HausmanagerManager
from .models import ARCHIVE_DAYS
from .schema import TASK_FIELDS


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_board_subscribe)
    websocket_api.async_register_command(hass, ws_complete)
    websocket_api.async_register_command(hass, ws_claim)
    websocket_api.async_register_command(hass, ws_set_duration)
    websocket_api.async_register_command(hass, ws_history)
    websocket_api.async_register_command(hass, ws_preferences)
    websocket_api.async_register_command(hass, ws_profiles_subscribe)
    websocket_api.async_register_command(hass, ws_profile_update)
    websocket_api.async_register_command(hass, ws_catalog_subscribe)
    websocket_api.async_register_command(hass, ws_task_save)
    websocket_api.async_register_command(hass, ws_task_remove)


# Schon während der Einrichtung, damit das Signal am Ende von async_setup_entry den Stand liefert
_READY = (ConfigEntryState.LOADED, ConfigEntryState.SETUP_IN_PROGRESS)


def _loaded_manager(hass: HomeAssistant) -> HausmanagerManager | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        manager = getattr(entry, "runtime_data", None)
        if entry.state in _READY and isinstance(manager, HausmanagerManager):
            return manager
    return None


def _may_maintain(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> bool:
    """Darf dieser Benutzer Aufgaben pflegen? Admins immer, andere nur mit Freigabe in den Einstellungen."""
    return connection.user.is_admin or any(
        connection.user.id in (entry.options.get(CONF_MAINTAIN_USERS) or [])
        for entry in hass.config_entries.async_entries(DOMAIN)
    )


def _require_maintain(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> None:
    if not _may_maintain(hass, connection):
        raise Unauthorized


def _board(hass: HomeAssistant, connection: websocket_api.ActiveConnection) -> dict[str, Any]:
    manager = _loaded_manager(hass)
    board = manager.board() if manager else {"loaded": False}
    return {**board, "can_maintain": _may_maintain(hass, connection)}


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/board/subscribe"})
@callback
def ws_board_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Anzeigedaten jetzt und nach jeder Änderung schicken."""

    @callback
    def send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _board(hass, connection)))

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


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/claim",
        vol.Required("occurrence_id"): str,
        vol.Required("person"): str,
    }
)
@websocket_api.async_response
async def ws_claim(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """„Wer war's?“ nach dem Auflösen: der Person gutschreiben und die Effekte zurückgeben."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        effects = await manager.async_claim(msg["occurrence_id"], msg["person"])
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], effects)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/set_duration",
        vol.Required("occurrence_id"): str,
        vol.Optional("minutes"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=0, max=24 * 60))),
    }
)
@websocket_api.async_response
async def ws_set_duration(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Zeitaufwand nur für diesen Termin, für alle Benutzer (auch Kinder). Gibt die neuen Punkte zurück."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        result = await manager.async_set_duration(
            msg["occurrence_id"], msg.get("minutes") or None, connection.user.id if connection.user else None
        )
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/history",
        vol.Required("start"): str,
        vol.Required("end"): str,
    }
)
@callback
def ws_history(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Verlauf: wer wann was erledigt hat, für alle Benutzer. Höchstens eine Saison am Stück."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        first, last = date.fromisoformat(msg["start"]), date.fromisoformat(msg["end"])
    except ValueError:
        connection.send_error(msg["id"], "invalid", "Daten als JJJJ-MM-TT angeben")
        return
    if last < first or (last - first).days > ARCHIVE_DAYS:
        connection.send_error(msg["id"], "invalid", f"Der Zeitraum darf höchstens {ARCHIVE_DAYS} Tage lang sein")
        return
    connection.send_result(
        msg["id"],
        {"today": manager.today().isoformat(), "entries": manager.history(first, last)},
    )


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/preferences"})
@callback
def ws_preferences(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Für die Bewertungsrunde: pro Person die Aufgaben, bei denen eine Vorliebe zählt."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    connection.send_result(msg["id"], {"persons": manager.preferences()})


def _profiles(hass: HomeAssistant) -> dict[str, Any]:
    manager = _loaded_manager(hass)
    return manager.profiles() if manager else {"loaded": False}


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/profiles/subscribe"})
@callback
def ws_profiles_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Profile aller Personen jetzt und nach jeder Änderung."""

    @callback
    def send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _profiles(hass)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_BOARD, send)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/profile/update",
        vol.Required("person_id"): str,
        vol.Optional("name"): vol.All(str, vol.Length(min=1, max=40)),
        vol.Optional("color"): vol.Match(r"^#[0-9a-fA-F]{6}$"),
        vol.Optional("show_points"): bool,
    }
)
@websocket_api.async_response
async def ws_profile_update(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Anzeigename, Farbe und „Punkte anzeigen“ ändern. Anteil, Kalender und Regeln bleiben unter „Konfigurieren“."""
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        person = await manager.async_update_profile(
            msg["person_id"], msg.get("name"), msg.get("color"), msg.get("show_points")
        )
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(
        msg["id"],
        {"person_id": person.id, "name": person.name, "color": person.color, "show_points": person.show_points},
    )


# --------------------------------------------------------------- Pflege (Admins und Freigegebene)


def _catalog(hass: HomeAssistant) -> dict[str, Any]:
    manager = _loaded_manager(hass)
    return manager.catalog() if manager else {"loaded": False}


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/catalog/subscribe"})
@callback
def ws_catalog_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Alle Aufgaben mit ihren Einstellungen, jetzt und nach jeder Änderung."""
    _require_maintain(hass, connection)

    @callback
    def send() -> None:
        # Die Freigabe kann wegfallen, während die Pflege offen ist
        if _may_maintain(hass, connection):
            connection.send_message(websocket_api.event_message(msg["id"], _catalog(hass)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_BOARD, send)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "hausmanager/task/save",
        vol.Optional("task_id"): str,
        vol.Required("task"): vol.Schema(TASK_FIELDS),
    }
)
@websocket_api.async_response
async def ws_task_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Aufgabe ändern (mit task_id, auch nur einzelne Felder) oder neu anlegen (ohne)."""
    _require_maintain(hass, connection)
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        if task_id := msg.get("task_id"):
            manager.get_task(task_id)
            task, _ = await manager.async_set_task({**msg["task"], "id": task_id})
        else:
            task = await manager.async_create_task(msg["task"])
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"task_id": task.id, "created": not msg.get("task_id")})


@websocket_api.websocket_command({vol.Required("type"): "hausmanager/task/remove", vol.Required("task_id"): str})
@websocket_api.async_response
async def ws_task_remove(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Aufgabe löschen. Offenes fällt weg, Erledigtes und Punkte bleiben."""
    _require_maintain(hass, connection)
    manager = _loaded_manager(hass)
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Hausmanager ist nicht geladen")
        return
    try:
        await manager.async_remove_task(msg["task_id"])
    except HausmanagerError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"])
