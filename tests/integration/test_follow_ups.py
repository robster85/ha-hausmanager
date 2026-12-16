"""Folgeaufgaben: sofort, nach einer Wartezeit oder nach einem Auslöser fällig. Alle Daten sind erfunden."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed

DOMAIN = "hausmanager"
RELEASED = "hausmanager_task_released"
WEDNESDAY = datetime(2026, 12, 16, 10, 0)

SAMPLE = {
    "persons": [{"name": "Alex"}, {"name": "Kim", "child": True, "share": 50}],
    "tasks": [
        # Start per Knopf; danach wartet der nächste Schritt, bis ihn etwas freigibt
        {
            "id": "start_a",
            "name": "Beispiel Start A",
            "rhythm": "on_demand",
            "duration": 5,
            "then": ["schritt_a"],
            "then_wait": None,
        },
        {
            "id": "start_b",
            "name": "Beispiel Start B",
            "rhythm": "on_demand",
            "duration": 5,
            "then": ["schritt_b"],
            "then_wait": None,
        },
        {
            "id": "schritt_a",
            "name": "Beispiel Schritt A",
            "rhythm": "on_demand",
            "duration": 5,
            "then": ["spaeter"],
            "then_wait": 90,
        },
        {
            "id": "schritt_b",
            "name": "Beispiel Schritt B",
            "rhythm": "on_demand",
            "duration": 15,
            "then": ["spaeter"],
            "then_wait": 24 * 60,
        },
        {"id": "spaeter", "name": "Beispiel später", "rhythm": "on_demand", "duration": 5, "then": ["ende"]},
        # Sofort danach, mit fester Person; was davor steht, darf auch weiter hinten im Import stehen
        {
            "id": "ende",
            "name": "Beispiel Ende",
            "rhythm": "on_demand",
            "duration": 20,
            "eligible": ["kim"],
            "then": ["nachher_alex", "nachher_kim"],
        },
        {
            "id": "nachher_alex",
            "name": "Beispiel nachher Alex",
            "rhythm": "on_demand",
            "duration": 5,
            "eligible": ["alex"],
        },
        {
            "id": "nachher_kim",
            "name": "Beispiel nachher Kim",
            "rhythm": "on_demand",
            "duration": 5,
            "eligible": ["kim"],
        },
        {"id": "pausiert", "name": "Beispiel pausiert", "rhythm": "on_demand", "duration": 5, "active": False},
    ],
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float = 5) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory, auto: bool = False) -> MockConfigEntry:
    freezer.move_to(WEDNESDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options={"auto_assign": auto})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    response = await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=service in ("trigger", "release")
    )
    await hass.async_block_till_done()
    return response


async def _do(hass: HomeAssistant, entry: MockConfigEntry, task_id: str, person: str = "alex") -> dict[str, Any]:
    """Aufgabe auslösen (oder freigeben) und gleich abhaken; gibt die Effekte zurück."""
    occ_id = (await _call(hass, "trigger", task_id=task_id))["occurrence_id"]
    return await entry.runtime_data.async_complete(occ_id, person)


def _occ(entry: MockConfigEntry, task_id: str, status: str | None = None) -> list[Any]:
    return [
        o
        for o in entry.runtime_data.occurrences.values()
        if o.task_id == task_id and (status is None or o.status == status)
    ]


async def test_follow_up_waits_for_release(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    events = async_capture_events(hass, RELEASED)
    effects = await _do(hass, entry, "start_a")
    [waiting] = _occ(entry, "schritt_a")
    assert (waiting.status, waiting.ready_at, waiting.assignee) == ("waiting", None, None)
    assert waiting.after == effects["occurrence_id"]
    assert effects["follow_ups"] == [
        {
            "occurrence_id": waiting.id,
            "task_id": "schritt_a",
            "name": "Beispiel Schritt A",
            "status": "waiting",
            "ready_at": None,
            "assignee": None,
        }
    ]
    # Wartendes steht in keiner Liste, die Karte zeigt es gesondert
    assert all(i["task_id"] != "schritt_a" for i in manager.board()["items"])
    assert manager.board()["waiting"] == [
        {
            "id": waiting.id,
            "task_id": "schritt_a",
            "name": "Beispiel Schritt A",
            "category": "Allgemein",
            "icon": None,
            "duration": 5,
            "points": 1,
            "ready_at": None,
            "after": "Beispiel Start A",
            "candidates": ["alex", "kim"],
        }
    ]
    await _settle(hass, freezer, 6 * 3600)
    assert waiting.status == "waiting"

    # Ein Gerät meldet „fertig“ und nennt alle möglichen Folgeschritte: fällig wird nur, was wartet
    response = await _call(hass, "release", task_id=["schritt_a", "schritt_b"])
    assert response == {"released": [waiting.id]}
    # Ohne Automatik landet es auf der Familienliste
    assert (waiting.status, waiting.due, waiting.assignee) == ("open", "2026-12-16", None)
    assert hass.states.get("todo.hausmanager_familie").state == "1"
    assert [e.data["occurrence_id"] for e in events] == [waiting.id]
    assert await _call(hass, "release", task_id=["schritt_a", "schritt_b"]) == {"released": []}
    assert manager.board()["waiting"] == []


async def test_follow_up_after_a_waiting_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    events = async_capture_events(hass, RELEASED)
    await _do(hass, entry, "start_a")
    await _do(hass, entry, "schritt_a")  # Knopf gibt den wartenden Schritt frei, dann abhaken
    [later] = _occ(entry, "spaeter")
    assert later.status == "waiting"
    assert dt_util.parse_datetime(later.ready_at) == datetime(2026, 12, 16, 11, 30, 5, tzinfo=UTC)
    await _settle(hass, freezer, 89 * 60)
    assert later.status == "waiting"
    await _settle(hass, freezer, 2 * 60)
    assert later.status == "open" and later.ready_at is None
    assert [e.data["task_id"] for e in events][-1] == "spaeter"


async def test_follow_ups_right_away_with_fixed_people(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    events = async_capture_events(hass, RELEASED)
    effects = await _do(hass, entry, "ende", "kim")
    alex, kim = _occ(entry, "nachher_alex", "open"), _occ(entry, "nachher_kim", "open")
    assert [o.assignee for o in alex + kim] == ["alex", "kim"]
    assert {f["status"] for f in effects["follow_ups"]} == {"open"}
    assert {e.data["task_id"] for e in events} == {"nachher_alex", "nachher_kim"}
    assert hass.states.get("todo.hausmanager_kim").state == "1"


async def test_each_completion_brings_its_own_follow_ups(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await _do(hass, entry, "start_a")
    await _do(hass, entry, "schritt_a")
    await _do(hass, entry, "start_b")
    await _do(hass, entry, "schritt_b")
    waiting = _occ(entry, "spaeter", "waiting")
    assert len(waiting) == 2
    # Der Knopf gibt zuerst frei, was am frühesten fällig würde
    first = min(waiting, key=lambda o: o.ready_at)
    assert (await _call(hass, "trigger", task_id="spaeter"))["occurrence_id"] == first.id
    assert first.status == "open"
    assert len(_occ(entry, "spaeter", "waiting")) == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_release_a_single_one_to_a_person(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await _do(hass, entry, "start_a")
    [waiting] = _occ(entry, "schritt_a")
    await _call(hass, "release", occurrence_id=waiting.id, person="kim")
    assert (waiting.status, waiting.assignee, waiting.manual) == ("open", "kim", True)
    with pytest.raises(ServiceValidationError, match="Nur wartende"):
        await _call(hass, "release", occurrence_id=waiting.id)
    with pytest.raises(ServiceValidationError, match="Unbekannte Aufgabe"):
        await _call(hass, "release", task_id=["gibt_es_nicht"])
    with pytest.raises(ServiceValidationError, match="fehlt"):
        await _call(hass, "release")


async def test_undo_takes_back_open_follow_ups(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    effects = await _do(hass, entry, "ende", "kim")
    [done] = _occ(entry, "nachher_kim")
    await manager.async_complete(done.id, "kim")
    await manager.async_undo(effects["occurrence_id"])
    # Erledigtes bleibt, Offenes fällt weg
    assert _occ(entry, "nachher_alex") == []
    assert [o.status for o in _occ(entry, "nachher_kim")] == ["done"]

    effects = await _do(hass, entry, "start_b")
    assert len(_occ(entry, "schritt_b", "waiting")) == 1
    await manager.async_undo(effects["occurrence_id"])
    assert _occ(entry, "schritt_b") == []


async def test_waiting_survives_a_restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await _do(hass, entry, "start_a")
    await _do(hass, entry, "schritt_a")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    [later] = _occ(entry, "spaeter")
    assert later.status == "waiting"
    # Während Home Assistant aus war, ist die Zeit abgelaufen: gleich nach dem Start fällig
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=3))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await _settle(hass, freezer)
    [later] = _occ(entry, "spaeter")
    assert later.status == "open"


async def test_follow_ups_are_checked(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    with pytest.raises(ServiceValidationError, match="Unbekannte Folgeaufgabe: fehlt"):
        await _call(hass, "set_task", task_id="ende", then=["fehlt"])
    assert manager.tasks["ende"].then == ["nachher_alex", "nachher_kim"]
    with pytest.raises(ServiceValidationError, match="Unbekannte Folgeaufgabe"):
        await _call(hass, "set_task", name="Beispiel neu", rhythm="on_demand", duration=5, then=["fehlt"])
    assert "beispiel_neu" not in manager.tasks
    with pytest.raises(ServiceValidationError, match="eigene Folgeaufgabe"):
        await _call(hass, "set_task", task_id="ende", then=["ende"])
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "import_data",
            {"tasks": [{"id": "ende", "then": ["fehlt"]}, {"id": "spaeter", "duration": 10}]},
            blocking=True,
            return_response=True,
        )
    assert (manager.tasks["ende"].then, manager.tasks["spaeter"].duration) == (["nachher_alex", "nachher_kim"], 5)
    # Wird eine Folgeaufgabe entfernt, verschwindet sie auch aus „Danach“
    await _call(hass, "remove_task", task_id="nachher_alex")
    await _settle(hass, freezer)
    assert manager.tasks["ende"].then == ["nachher_kim"]


async def test_inactive_follow_ups_and_tiles(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    await _call(hass, "set_task", task_id="ende", then=["pausiert", "nachher_kim"])
    await _settle(hass, freezer)
    await _do(hass, entry, "ende", "kim")
    assert _occ(entry, "pausiert") == []
    assert len(_occ(entry, "nachher_kim", "open")) == 1
    # Kacheln „bei Bedarf“ nur für Aufgaben, die nicht von selbst kommen; Knöpfe gibt es für alle
    assert [t["task_id"] for t in manager.board()["on_demand"]] == ["nachher_alex", "start_a", "start_b"]
    assert hass.states.get("button.hausmanager_beispiel_spater") is not None


async def test_released_follow_ups_are_assigned_automatically(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    entry = await _setup(hass, freezer, auto=True)
    await _do(hass, entry, "start_a")
    await _do(hass, entry, "start_b")
    released = await _call(hass, "release", task_id=["schritt_a", "schritt_b"])
    assert len(released["released"]) == 2
    # Wer im Verhältnis zum Anteil weniger hat, bekommt den nächsten Schritt
    owners = {o.task_id: o.assignee for o in entry.runtime_data.occurrences.values() if o.status == "open"}
    assert set(owners.values()) <= {"alex", "kim"} and None not in owners.values()
    assert all(not o.manual for o in entry.runtime_data.occurrences.values() if o.status == "open")
