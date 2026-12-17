"""Einrichtung und Pflege-Dialog „Konfigurieren“. Alle Namen sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Die verzögerte Neuladung nach Änderungen an Personen/Knöpfen abwarten."""
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _open(hass: HomeAssistant, entry: MockConfigEntry, step: str) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": step})


async def _send(hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]) -> dict[str, Any]:
    return await hass.config_entries.options.async_configure(result["flow_id"], user_input)


def _registered(hass: HomeAssistant) -> set[str]:
    return {e.entity_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN}


async def test_user_flow_creates_one_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hausmanager"
    assert result["data"] == {}
    await hass.async_block_till_done()
    assert hass.states.get("todo.hausmanager_familie") is not None

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_need_loaded_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


async def test_options_menu_and_empty_aborts(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == [
        "person_add",
        "person_edit",
        "person_remove",
        "task_add",
        "task_edit",
        "task_remove",
        "settings",
    ]
    for step, reason in (
        ("person_edit", "no_persons"),
        ("person_remove", "no_persons"),
        ("task_edit", "no_tasks"),
        ("task_remove", "no_tasks"),
    ):
        result = await _open(hass, entry, step)
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == reason


async def test_person_add_edit_remove(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass)

    result = await _open(hass, entry, "person_add")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "person_add"
    result = await _send(hass, result, {"name": " Alex ", "child": False, "color": [255, 152, 0]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    person = entry.runtime_data.persons["alex"]
    assert (person.name, person.child, person.color, person.person_entity) == ("Alex", False, "#ff9800", None)
    await _settle(hass, freezer)
    assert {"todo.hausmanager_alex", "sensor.hausmanager_alex_punkte"} <= _registered(hass)

    # Gleicher Name noch einmal und leerer Name werden im Formular abgefangen
    result = await _open(hass, entry, "person_add")
    result = await _send(hass, result, {"name": "alex", "child": True, "color": [0, 0, 0]})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "person_exists"}
    result = await _send(hass, result, {"name": "   ", "child": True, "color": [0, 0, 0]})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid"}
    assert result["description_placeholders"]["error"]
    assert list(entry.runtime_data.persons) == ["alex"]

    # Bearbeiten behält die ID, auch wenn sich der Name ändert
    result = await _open(hass, entry, "person_edit")
    assert result["step_id"] == "person_edit"
    result = await _send(hass, result, {"person_id": "alex"})
    assert result["step_id"] == "person_form"
    result = await _send(hass, result, {"name": "Alex B.", "child": True, "color": [0, 0, 255]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    person = entry.runtime_data.persons["alex"]
    assert (person.name, person.child, person.color) == ("Alex B.", True, "#0000ff")
    await _settle(hass, freezer)
    assert "sensor.hausmanager_alex_punkte" in _registered(hass)

    result = await _open(hass, entry, "person_remove")
    result = await _send(hass, result, {"person_id": "alex"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await _settle(hass, freezer)
    assert entry.runtime_data.persons == {}
    assert _registered(hass) == {"todo.hausmanager_familie"}


async def test_task_add_edit_remove(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(SATURDAY)
    entry = await _setup(hass)
    await hass.services.async_call(
        DOMAIN, "set_person", {"name": "Kim", "child": True}, blocking=True, return_response=True
    )
    await _settle(hass, freezer)

    result = await _open(hass, entry, "task_add")
    assert result["step_id"] == "task_add"
    form = {
        "name": "Beispiel Bedarf",
        "category": "Beispiele",
        "rhythm": "on_demand",
        "duration": 12,
        "eligible": ["kim"],
        "max_postpone_days": 3,
        "trigger_hint": "  Kiste voll  ",
        "icon": "mdi:basket",
        "active": True,
    }
    result = await _send(hass, result, form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    task = entry.runtime_data.tasks["beispiel_bedarf"]
    assert (task.category, task.duration, task.points, task.eligible, task.trigger_hint, task.icon) == (
        "Beispiele",
        12,
        3,
        ["kim"],
        "Kiste voll",
        "mdi:basket",
    )
    await _settle(hass, freezer)
    assert "button.hausmanager_beispiel_bedarf" in _registered(hass)

    # Gleicher Name noch einmal und leerer Name werden im Formular abgefangen
    result = await _open(hass, entry, "task_add")
    result = await _send(hass, result, {**form, "name": "Beispiel bedarf"})
    assert result["errors"] == {"base": "task_exists"}
    result = await _send(hass, result, {**form, "name": "  "})
    assert result["errors"] == {"base": "invalid"}
    assert list(entry.runtime_data.tasks) == ["beispiel_bedarf"]

    # Bearbeiten: aus „bei Bedarf“ wird samstags, der Knopf verschwindet
    result = await _open(hass, entry, "task_edit")
    assert result["step_id"] == "task_edit"
    result = await _send(hass, result, {"task_id": "beispiel_bedarf"})
    assert result["step_id"] == "task_form"
    form = {
        "name": "Beispiel Samstag",
        "category": "Beispiele",
        "rhythm": "weekly",
        "duration": 20,
        "weekdays": ["sat", "sun"],
        "max_postpone_days": 1,
        "deadline_days": 2,
        "own_duty": True,
        "start": "2027-01-09",
        "active": True,
    }
    # Eine eigene Pflicht braucht eine feste Zuständigkeit
    result = await _send(hass, result, form)
    assert (result["type"], result["errors"]) == (FlowResultType.FORM, {"base": "invalid"})
    assert "fest zuständige" in result["description_placeholders"]["error"]
    result = await _send(hass, result, {**form, "own_duty": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    task = entry.runtime_data.tasks["beispiel_bedarf"]
    assert (task.deadline_days, task.own_duty, task.day_calendar) == (2, False, None)
    assert (task.name, task.rhythm, task.weekdays, task.eligible, task.trigger_hint, task.start, task.icon) == (
        "Beispiel Samstag",
        "weekly",
        [5, 6],
        [],
        None,
        "2027-01-09",
        None,
    )
    await _settle(hass, freezer)
    assert "button.hausmanager_beispiel_bedarf" not in _registered(hass)

    result = await _open(hass, entry, "task_remove")
    result = await _send(hass, result, {"task_id": "beispiel_bedarf"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.tasks == {}
    assert entry.runtime_data.occurrences == {}


async def test_task_follow_ups_in_the_form(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(SATURDAY)
    entry = await _setup(hass)
    base = {"category": "Beispiele", "rhythm": "on_demand", "duration": 5, "max_postpone_days": 0, "active": True}
    for name in ("Beispiel zuerst", "Beispiel danach"):
        result = await _open(hass, entry, "task_add")
        result = await _send(hass, result, {**base, "name": name})
        assert result["type"] is FlowResultType.CREATE_ENTRY
    task = entry.runtime_data.tasks["beispiel_zuerst"]
    assert (task.then, task.then_wait) == ([], 0)

    # Folgeaufgabe mit leerer Wartezeit: wartet auf einen Auslöser; die Aufgabe selbst steht nicht zur Wahl
    result = await _open(hass, entry, "task_edit")
    result = await _send(hass, result, {"task_id": "beispiel_zuerst"})
    then_field = next(k for k in result["data_schema"].schema if k == "then")
    choices = [o["value"] for o in result["data_schema"].schema[then_field].config["options"]]
    assert choices == ["beispiel_danach"]
    result = await _send(hass, result, {**base, "name": "Beispiel zuerst", "then": ["beispiel_danach"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    task = entry.runtime_data.tasks["beispiel_zuerst"]
    assert (task.then, task.then_wait) == (["beispiel_danach"], None)

    result = await _open(hass, entry, "task_edit")
    result = await _send(hass, result, {"task_id": "beispiel_zuerst"})
    result = await _send(
        hass, result, {**base, "name": "Beispiel zuerst", "then": ["beispiel_danach"], "then_wait": 45}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    task = entry.runtime_data.tasks["beispiel_zuerst"]
    assert (task.then, task.then_wait) == (["beispiel_danach"], 45)
    await _settle(hass, freezer)
