"""Ende-zu-Ende mit Home Assistant. Alle Personen und Aufgaben sind erfunden."""

from datetime import date, datetime, timedelta

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import _load_services_file
from homeassistant.loader import async_get_integration
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # in der Test-Zeitzone ebenfalls Samstag

SAMPLE = {
    "persons": [
        {"name": "Alex"},
        {"name": "Kim", "child": True, "color": "#ff9800"},
    ],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
        {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat", "eligible": ["kim"]},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5},
        {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15, "max_postpone_days": 2},
    ],
}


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


async def _setup_with_sample(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = await _setup(hass)
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


def _ids(hass: HomeAssistant) -> set[str]:
    return {e.entity_id for e in er.async_get(hass).entities.values() if e.platform == DOMAIN}


async def test_empty_setup_has_only_family_list(hass: HomeAssistant) -> None:
    await _setup(hass)
    assert _ids(hass) == {"todo.hausmanager_familie"}
    assert hass.states.get("todo.hausmanager_familie").state == "0"


async def test_import_creates_entities_and_plan(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(SATURDAY)
    entry = await _setup(hass)
    result = await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    assert result == {"persons_created": 2, "persons_updated": 0, "tasks_created": 4, "tasks_updated": 0}
    await _settle(hass, freezer)

    assert _ids(hass) == {
        "todo.hausmanager_familie",
        "todo.hausmanager_alex",
        "todo.hausmanager_kim",
        "sensor.hausmanager_alex_punkte",
        "sensor.hausmanager_kim_punkte",
        "button.hausmanager_beispiel_bedarf",
    }
    # Samstag: täglich + monatlich (nie erledigt) auf der Familienliste, Samstag bei Kim (einzige infrage)
    assert hass.states.get("todo.hausmanager_familie").state == "2"
    assert hass.states.get("todo.hausmanager_kim").state == "1"
    assert hass.states.get("sensor.hausmanager_kim_punkte").attributes["child"] is True
    assert entry.runtime_data.tasks["beispiel_samstag"].weekday == 5


async def test_complete_and_undo_via_todo(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_samstag")
    events = []
    hass.bus.async_listen("hausmanager_task_completed", lambda e: events.append(e.data))

    await hass.services.async_call(
        "todo",
        "update_item",
        {"item": occ.id, "status": "completed"},
        target={"entity_id": "todo.hausmanager_kim"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.hausmanager_kim_punkte").state == "4"
    assert events[0]["points"] == 4 and events[0]["person"] == "kim"

    await hass.services.async_call(
        "todo",
        "update_item",
        {"item": occ.id, "status": "needs_action"},
        target={"entity_id": "todo.hausmanager_kim"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.hausmanager_kim_punkte").state == "0"


async def test_done_item_stays_until_local_midnight(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Abends ist in UTC schon der nächste Tag. Erledigtes bleibt trotzdem bis Mitternacht vor Ort sichtbar."""
    await hass.config.async_set_time_zone("America/Los_Angeles")
    freezer.move_to(datetime(2026, 12, 19, 6, 0))  # Freitag, 22:00 vor Ort
    entry = await _setup(hass)
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    occ = next(o for o in entry.runtime_data.occurrences.values() if o.task_id == "beispiel_taglich")

    await hass.services.async_call(
        "todo",
        "update_item",
        {"item": occ.id, "status": "completed"},
        target={"entity_id": "todo.hausmanager_familie"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert occ.done_at.startswith("2026-12-18T22:00")
    result = await hass.services.async_call(
        "todo", "get_items", {}, target={"entity_id": "todo.hausmanager_familie"}, blocking=True, return_response=True
    )
    items = {item["uid"]: item["status"] for item in result["todo.hausmanager_familie"]["items"]}
    assert items[occ.id] == "completed"


async def test_skip_counts_for_rhythm(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_monatlich")

    await hass.services.async_call(DOMAIN, "skip", {"occurrence_id": occ.id}, blocking=True)
    assert occ.status == "skipped" and occ.points == 0
    assert manager.tasks["beispiel_monatlich"].last_done == "2026-12-19"

    await manager.async_generate(date(2026, 12, 20))
    assert [o.status for o in manager.occurrences.values() if o.task_id == "beispiel_monatlich"] == ["skipped"]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "skip", {"occurrence_id": occ.id}, blocking=True)


async def test_fireworks_and_gem(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    manager.persons["kim"].points = 48
    events = []
    hass.bus.async_listen("hausmanager_task_completed", lambda e: events.append(e.data))

    occ = await manager.async_trigger("beispiel_bedarf", "kim")  # 5 min → 1 P → 49
    await manager.async_complete(occ.id)
    occ = await manager.async_trigger("beispiel_bedarf", "kim")  # → 50: Feuerwerk + Edelstein
    await manager.async_complete(occ.id)
    await hass.async_block_till_done()

    last = max(events, key=lambda e: e["total"])
    assert last["total"] == 50
    assert last["fireworks"] is True
    assert last["gems"] == ["Rubin"]
    assert hass.states.get("sensor.hausmanager_kim_punkte").attributes["gems"] == 1


async def test_button_triggers_family_task(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _setup_with_sample(hass, freezer)
    await hass.services.async_call(
        "button", "press", target={"entity_id": "button.hausmanager_beispiel_bedarf"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("todo.hausmanager_familie").state == "3"
    # zweites Drücken legt nichts doppelt an
    await hass.services.async_call(
        "button", "press", target={"entity_id": "button.hausmanager_beispiel_bedarf"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("todo.hausmanager_familie").state == "3"


async def test_postpone_limit(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_monatlich")

    await hass.services.async_call(DOMAIN, "postpone", {"occurrence_id": occ.id, "days": 2}, blocking=True)
    assert manager.occurrences[occ.id].due == "2026-12-21"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "postpone", {"occurrence_id": occ.id, "days": 1}, blocking=True)


async def test_set_task_updates_and_validates(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data

    result = await hass.services.async_call(
        DOMAIN, "set_task", {"task_id": "beispiel_taglich", "duration": 25}, blocking=True, return_response=True
    )
    assert result == {"task_id": "beispiel_taglich", "created": False}
    assert manager.tasks["beispiel_taglich"].duration == 25

    with pytest.raises(ServiceValidationError):  # unbekannte Person
        await hass.services.async_call(
            DOMAIN,
            "set_task",
            {"name": "Neu", "rhythm": "daily", "duration": 5, "eligible": ["niemand"]},
            blocking=True,
            return_response=True,
        )
    with pytest.raises(ServiceValidationError):  # Pflichtfelder fehlen
        await hass.services.async_call(DOMAIN, "set_task", {"name": "Neu"}, blocking=True, return_response=True)
    with pytest.raises((vol.Invalid, ServiceValidationError)):  # Rhythmus ungültig
        await hass.services.async_call(
            DOMAIN,
            "set_task",
            {"name": "Neu", "rhythm": "manchmal", "duration": 5},
            blocking=True,
            return_response=True,
        )
    assert "neu" not in manager.tasks


async def test_import_is_all_or_nothing(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    bad = {
        "tasks": [
            {"name": "Gut", "rhythm": "daily", "duration": 5},
            {"name": "Schlecht", "rhythm": "daily", "duration": 5, "default_assignee": "niemand"},
        ]
    }
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "import_data", bad, blocking=True, return_response=True)
    assert "gut" not in manager.tasks


async def test_reserved_family_id(hass: HomeAssistant) -> None:
    await _setup(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "set_person", {"person_id": "family", "name": "X"}, blocking=True, return_response=True
        )


async def test_remove_person_moves_tasks_and_entities(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    await hass.services.async_call(DOMAIN, "remove_person", {"person_id": "kim"}, blocking=True)
    await _settle(hass, freezer)

    manager = entry.runtime_data
    assert "kim" not in manager.persons
    assert manager.tasks["beispiel_samstag"].eligible == []
    assert "todo.hausmanager_kim" not in _ids(hass)
    assert "sensor.hausmanager_kim_punkte" not in _ids(hass)
    # Kims offener Termin liegt jetzt auf der Familienliste
    assert hass.states.get("todo.hausmanager_familie").state == "3"


async def test_remove_task_removes_button(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    await hass.services.async_call(DOMAIN, "remove_task", {"task_id": "beispiel_bedarf"}, blocking=True)
    await _settle(hass, freezer)
    assert "beispiel_bedarf" not in entry.runtime_data.tasks
    assert "button.hausmanager_beispiel_bedarf" not in _ids(hass)


async def test_export(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _setup_with_sample(hass, freezer)
    data = await hass.services.async_call(DOMAIN, "export_data", {}, blocking=True, return_response=True)
    assert {p["id"] for p in data["persons"]} == {"alex", "kim"}
    assert len(data["tasks"]) == 4
    assert len(data["occurrences"]) == 3


async def test_data_survives_restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup_with_sample(hass, freezer)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert set(entry.runtime_data.persons) == {"alex", "kim"}
    assert hass.states.get("todo.hausmanager_familie").state == "2"


async def test_unload(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_actions_file_is_valid(hass: HomeAssistant) -> None:
    """services.yaml besteht die Prüfung von Home Assistant (sonst käme {} zurück)."""
    integration = await async_get_integration(hass, DOMAIN)
    services = await hass.async_add_executor_job(_load_services_file, integration)
    assert set(services) == {
        "complete",
        "undo",
        "postpone",
        "skip",
        "assign",
        "trigger",
        "generate",
        "auto_assign",
        "set_person",
        "remove_person",
        "set_task",
        "remove_task",
        "import_data",
        "export_data",
    }


async def test_removing_the_integration_deletes_its_data(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_storage: dict
) -> None:
    entry = await _setup_with_sample(hass, freezer)
    assert "hausmanager.data" in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "hausmanager.data" not in hass_storage


async def test_restart_does_not_repeat_todays_items(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Heute Abgehaktes oder Verschobenes kommt nach einem Neustart nicht noch einmal, am nächsten Tag schon."""
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    daily = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_taglich")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": daily.id, "person": "alex"}, blocking=True)
    monthly = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_monatlich")
    await hass.services.async_call(DOMAIN, "postpone", {"occurrence_id": monthly.id, "days": 1}, blocking=True)

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    result = await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert result == {"created": 0}
    manager = entry.runtime_data
    assert sorted(o.task_id for o in manager.occurrences.values()) == [
        "beispiel_monatlich",
        "beispiel_samstag",
        "beispiel_taglich",
    ]
    assert await manager.async_generate(date(2026, 12, 20)) == 1


async def test_data_from_older_versions(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_storage: dict
) -> None:
    """Gespeicherte Daten ohne Erzeugungsdatum: was heute schon erledigt ist, entsteht nicht neu."""
    freezer.move_to(SATURDAY)
    hass_storage["hausmanager.data"] = {
        "version": 1,
        "minor_version": 1,
        "key": "hausmanager.data",
        "data": {
            "persons": [{"id": "alex", "name": "Alex"}],
            "tasks": [
                {"id": "beispiel", "name": "Beispiel", "rhythm": "daily", "duration": 10, "last_done": "2026-12-19"}
            ],
            "occurrences": [
                {
                    "task_id": "beispiel",
                    "due": "2026-12-19",
                    "status": "done",
                    "id": "erledigt",
                    "done_at": "2026-12-19T09:00:00-08:00",
                }
            ],
        },
    }
    entry = await _setup(hass)
    assert list(entry.runtime_data.occurrences) == ["erledigt"]
    assert entry.runtime_data.tasks["beispiel"].last_generated == "2026-12-19"


async def test_undo_restores_last_done(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Zurückgenommenes Abhaken zählt nicht als Erledigung, sonst wäre eine monatliche Aufgabe weg."""
    entry = await _setup_with_sample(hass, freezer)
    manager = entry.runtime_data
    task = manager.tasks["beispiel_monatlich"]
    task.last_done = "2026-11-01"
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_monatlich")

    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)
    assert task.last_done == "2026-12-19"
    await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": occ.id}, blocking=True)
    assert (task.last_done, occ.status) == ("2026-11-01", "open")
