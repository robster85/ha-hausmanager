"""Hausmanager: Haushaltsplaner für Home Assistant.

Der Code enthält nur die Mechanik. Personen und Aufgaben werden in Home
Assistant angelegt, über den Dialog „Konfigurieren“ oder über Aktionen.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from . import websocket
from .const import (
    ATTR_DAY,
    ATTR_DAYS,
    ATTR_MANUAL,
    ATTR_OCCURRENCE_ID,
    ATTR_PERSON,
    ATTR_PERSON_ID,
    ATTR_PERSONS,
    ATTR_PREFERENCE,
    ATTR_TASK_ID,
    ATTR_TASKS,
    CARD_DIR,
    CARD_FILE,
    CARD_URL_BASE,
    DOMAIN,
    SERVICE_ASSIGN,
    SERVICE_AUTO_ASSIGN,
    SERVICE_COMPLETE,
    SERVICE_EXPORT_DATA,
    SERVICE_GENERATE,
    SERVICE_IMPORT_DATA,
    SERVICE_POSTPONE,
    SERVICE_PULL,
    SERVICE_RELEASE,
    SERVICE_REMOVE_PERSON,
    SERVICE_REMOVE_TASK,
    SERVICE_SET_PERSON,
    SERVICE_SET_PREFERENCE,
    SERVICE_SET_TASK,
    SERVICE_SKIP,
    SERVICE_TRIGGER,
    SERVICE_UNDO,
    SIGNAL_BOARD,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .manager import HausmanagerError, HausmanagerManager
from .models import MAX_BUFFER, MAX_THEN_WAIT, PREFERENCES, RHYTHMS, TIMES_OF_DAY, WEEK_PARITIES, WEEKDAYS

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.TODO, Platform.SENSOR, Platform.BUTTON]

type HausmanagerConfigEntry = ConfigEntry[HausmanagerManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_OPTIONAL_STR = vol.Any(None, cv.string)

PERSON_FIELDS = {
    vol.Optional("name"): cv.string,
    vol.Optional("child"): cv.boolean,
    vol.Optional("color"): vol.Match(r"^#[0-9a-fA-F]{6}$"),
    vol.Optional("person_entity"): vol.Any(None, cv.entity_domain("person")),
    vol.Optional("share"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("calendars"): vol.All(cv.ensure_list, [cv.entity_domain("calendar")]),
    vol.Optional("buffer"): vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_BUFFER)),
    vol.Optional("load_calendar"): vol.Any(None, cv.entity_domain("calendar")),
    vol.Optional("load_keywords"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("load_share"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("prefs"): {cv.string: vol.In(PREFERENCES)},
}

TASK_FIELDS = {
    vol.Optional("name"): cv.string,
    vol.Optional("rhythm"): vol.In(RHYTHMS),
    vol.Optional("duration"): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
    vol.Optional("category"): cv.string,
    vol.Optional("weekday"): vol.Any(None, vol.In(WEEKDAYS), vol.All(vol.Coerce(int), vol.Range(min=0, max=6))),
    vol.Optional("week_parity"): vol.Any(None, vol.In(WEEK_PARITIES)),
    vol.Optional("time_of_day"): vol.Any(None, vol.In(TIMES_OF_DAY)),
    vol.Optional("eligible"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("default_assignee"): _OPTIONAL_STR,
    vol.Optional("max_postpone_days"): vol.All(vol.Coerce(int), vol.Range(min=0, max=365)),
    vol.Optional("area"): _OPTIONAL_STR,
    vol.Optional("trigger_hint"): _OPTIONAL_STR,
    vol.Optional("icon"): vol.Any(None, "", cv.icon),
    vol.Optional("start"): vol.Any(None, cv.date),
    vol.Optional("then"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("then_wait"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_THEN_WAIT))),
    vol.Optional("active"): cv.boolean,
}


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Aktionen, Websocket-Befehle und die Dashboard-Karte einmalig registrieren."""
    _register_services(hass)
    websocket.async_register(hass)
    await _async_register_card(hass)
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Die Karte ausliefern und in jedem Dashboard laden, ohne Eintrag unter „Ressourcen“."""
    if hass.http is None:
        return  # ohne Webserver, z. B. in Tests
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL_BASE, str(Path(__file__).parent / CARD_DIR), cache_headers=False)]
    )
    version = (await async_get_integration(hass, DOMAIN)).version
    try:
        add_extra_js_url(hass, f"{CARD_URL_BASE}/{CARD_FILE}?v={version}")
    except KeyError:
        _LOGGER.warning("Frontend nicht geladen, die Hausmanager-Karte steht nicht zur Verfügung")


async def async_setup_entry(hass: HomeAssistant, entry: HausmanagerConfigEntry) -> bool:
    manager = HausmanagerManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    entry.async_on_unload(manager.async_shutdown)

    async def _generate(_: Any = None) -> None:
        await manager.async_generate()

    if hass.state is CoreState.running:
        await _generate()
    else:
        # Beim Start erst, wenn alles geladen ist: die Zuteilung braucht die Kalender
        entry.async_on_unload(async_at_started(hass, _generate))
    entry.async_on_unload(async_track_time_change(hass, _generate, hour=0, minute=0, second=5))
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_remove_stale_entities(hass, entry, manager)
    async_dispatcher_send(hass, SIGNAL_BOARD)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: HausmanagerConfigEntry) -> None:
    """Automatik eingeschaltet: was offen und ohne Person ist, gleich verteilen."""
    manager = entry.runtime_data
    if manager.auto_assign:
        await manager.async_auto_assign()
    async_dispatcher_send(hass, SIGNAL_BOARD)


async def async_unload_entry(hass: HomeAssistant, entry: HausmanagerConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_dispatcher_send(hass, SIGNAL_BOARD)  # die Karte zeigt dann „nicht geladen“
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Beim Löschen der Integration auch die gespeicherten Daten löschen."""
    await Store(hass, STORAGE_VERSION, STORAGE_KEY).async_remove()


@callback
def _async_remove_stale_entities(hass: HomeAssistant, entry: ConfigEntry, manager: HausmanagerManager) -> None:
    """Entitäten entfernen, deren Person oder Bedarfs-Aufgabe es nicht mehr gibt."""
    registry = er.async_get(hass)
    expected = manager.expected_unique_ids()
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in expected:
            registry.async_remove(entity.entity_id)


def _manager(hass: HomeAssistant) -> HausmanagerManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Hausmanager ist nicht eingerichtet")
    return entries[0].runtime_data


async def _run[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except HausmanagerError as err:
        raise ServiceValidationError(str(err)) from err


def _register_services(hass: HomeAssistant) -> None:
    async def complete(call: ServiceCall) -> None:
        await _run(_manager(hass).async_complete(call.data[ATTR_OCCURRENCE_ID], call.data.get(ATTR_PERSON) or None))

    async def undo(call: ServiceCall) -> None:
        await _run(_manager(hass).async_undo(call.data[ATTR_OCCURRENCE_ID]))

    async def postpone(call: ServiceCall) -> None:
        await _run(_manager(hass).async_postpone(call.data[ATTR_OCCURRENCE_ID], call.data[ATTR_DAYS]))

    async def skip(call: ServiceCall) -> None:
        await _run(_manager(hass).async_skip(call.data[ATTR_OCCURRENCE_ID]))

    async def assign(call: ServiceCall) -> None:
        await _run(
            _manager(hass).async_assign(
                call.data[ATTR_OCCURRENCE_ID], call.data.get(ATTR_PERSON) or None, call.data[ATTR_MANUAL]
            )
        )

    async def trigger(call: ServiceCall) -> ServiceResponse:
        occ = await _run(_manager(hass).async_trigger(call.data[ATTR_TASK_ID], call.data.get(ATTR_PERSON)))
        return {"occurrence_id": occ.id}

    async def pull(call: ServiceCall) -> ServiceResponse:
        data = call.data
        occ = await _run(_manager(hass).async_pull(data[ATTR_TASK_ID], data.get(ATTR_DAY), data.get(ATTR_PERSON)))
        return {"occurrence_id": occ.id, "pulled_from": occ.pulled_from}

    async def release(call: ServiceCall) -> ServiceResponse:
        data = call.data
        occs = await _run(
            _manager(hass).async_release(data.get(ATTR_OCCURRENCE_ID), data.get(ATTR_TASK_ID), data.get(ATTR_PERSON))
        )
        return {"released": [o.id for o in occs]}

    async def set_preference(call: ServiceCall) -> None:
        data = call.data
        await _run(_manager(hass).async_set_preference(data[ATTR_PERSON], data[ATTR_TASK_ID], data[ATTR_PREFERENCE]))

    async def generate(call: ServiceCall) -> ServiceResponse:
        return {"created": await _run(_manager(hass).async_generate())}

    async def auto_assign(call: ServiceCall) -> ServiceResponse:
        return {"assigned": await _run(_manager(hass).async_auto_assign())}

    async def set_person(call: ServiceCall) -> ServiceResponse:
        data = dict(call.data)
        if person_id := data.pop(ATTR_PERSON_ID, None):
            data["id"] = person_id
        person, created = await _run(_manager(hass).async_set_person(data))
        return {"person_id": person.id, "created": created}

    async def remove_person(call: ServiceCall) -> None:
        await _run(_manager(hass).async_remove_person(call.data[ATTR_PERSON_ID]))

    async def set_task(call: ServiceCall) -> ServiceResponse:
        data = dict(call.data)
        if task_id := data.pop(ATTR_TASK_ID, None):
            data["id"] = task_id
        task, created = await _run(_manager(hass).async_set_task(data))
        return {"task_id": task.id, "created": created}

    async def remove_task(call: ServiceCall) -> None:
        await _run(_manager(hass).async_remove_task(call.data[ATTR_TASK_ID]))

    async def import_data(call: ServiceCall) -> ServiceResponse:
        return await _run(_manager(hass).async_import(call.data[ATTR_PERSONS], call.data[ATTR_TASKS]))

    async def export_data(call: ServiceCall) -> ServiceResponse:
        return _manager(hass).export()

    occ = {vol.Required(ATTR_OCCURRENCE_ID): cv.string}
    person = {vol.Optional(ATTR_PERSON): cv.string}
    optional = SupportsResponse.OPTIONAL

    def register(name, handler, schema: dict, response: SupportsResponse = SupportsResponse.NONE) -> None:
        hass.services.async_register(DOMAIN, name, handler, vol.Schema(schema), supports_response=response)

    register(SERVICE_COMPLETE, complete, {**occ, **person})
    register(SERVICE_UNDO, undo, occ)
    register(
        SERVICE_POSTPONE, postpone, {**occ, vol.Required(ATTR_DAYS): vol.All(vol.Coerce(int), vol.Range(min=1, max=60))}
    )
    register(SERVICE_SKIP, skip, occ)
    register(SERVICE_ASSIGN, assign, {**occ, **person, vol.Optional(ATTR_MANUAL, default=True): cv.boolean})
    register(SERVICE_TRIGGER, trigger, {vol.Required(ATTR_TASK_ID): cv.string, **person}, optional)
    register(
        SERVICE_PULL, pull, {vol.Required(ATTR_TASK_ID): cv.string, vol.Optional(ATTR_DAY): cv.date, **person}, optional
    )
    register(
        SERVICE_RELEASE,
        release,
        {
            vol.Optional(ATTR_OCCURRENCE_ID): cv.string,
            vol.Optional(ATTR_TASK_ID): vol.All(cv.ensure_list, [cv.string]),
            **person,
        },
        optional,
    )
    register(
        SERVICE_SET_PREFERENCE,
        set_preference,
        {
            vol.Required(ATTR_PERSON): cv.string,
            vol.Required(ATTR_TASK_ID): cv.string,
            vol.Required(ATTR_PREFERENCE): vol.In(PREFERENCES),
        },
    )
    register(SERVICE_GENERATE, generate, {}, optional)
    register(SERVICE_AUTO_ASSIGN, auto_assign, {}, optional)
    register(SERVICE_SET_PERSON, set_person, {vol.Optional(ATTR_PERSON_ID): cv.string, **PERSON_FIELDS}, optional)
    register(SERVICE_REMOVE_PERSON, remove_person, {vol.Required(ATTR_PERSON_ID): cv.string})
    register(SERVICE_SET_TASK, set_task, {vol.Optional(ATTR_TASK_ID): cv.string, **TASK_FIELDS}, optional)
    register(SERVICE_REMOVE_TASK, remove_task, {vol.Required(ATTR_TASK_ID): cv.string})
    register(
        SERVICE_IMPORT_DATA,
        import_data,
        {
            vol.Optional(ATTR_PERSONS, default=list): [vol.Schema({vol.Optional("id"): cv.string, **PERSON_FIELDS})],
            vol.Optional(ATTR_TASKS, default=list): [vol.Schema({vol.Optional("id"): cv.string, **TASK_FIELDS})],
        },
        optional,
    )
    register(SERVICE_EXPORT_DATA, export_data, {}, SupportsResponse.ONLY)
