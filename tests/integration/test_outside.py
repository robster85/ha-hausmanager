"""Von außen: Regeln setzen und lösen auf, Kalender für freie Tage, Monate, Aussetzen von Aufgabe, Person, Haushalt.

Alle Personen, Entitäten, Kalender und Aufgaben sind erfunden.
"""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed

from .test_day_rules import FakeCalendar, _calendar

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr
DEVICE = "sensor.beispiel_geraet"
DAYS = "sensor.beispiel_tage"
MODE = "input_select.beispiel_modus"
FREE = "calendar.beispiel_frei"

EMPTY = {
    "name": "Beispiel ausräumen",
    "rhythm": "on_demand",
    "duration": 10,
    "rules": [
        {"effect": "set", "entity": DEVICE, "to": "fertig", "label": "Gerät fertig"},
        {"effect": "resolve", "entity": DEVICE, "to": "läuft"},
    ],
}
PERSONS = [{"name": "Alex"}, {"name": "Kim"}]


async def _setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tasks: list[dict[str, Any]],
    persons: list[dict[str, Any]] = PERSONS,
    options: dict[str, Any] | None = None,
) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    hass.states.async_set(DEVICE, "aus")
    hass.states.async_set(DAYS, "5")
    hass.states.async_set(MODE, "Zuhause")
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "import_data", {"persons": persons, "tasks": tasks}, blocking=True, return_response=True
    )
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    await _tick(hass, freezer, 5)
    return entry


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _state(hass: HomeAssistant, entity_id: str, state: str) -> None:
    hass.states.async_set(entity_id, state)
    await hass.async_block_till_done()


def _occs(entry: MockConfigEntry, task_id: str, status: str | None = "open") -> list[Any]:
    return [
        o
        for o in entry.runtime_data.occurrences.values()
        if o.task_id == task_id and (status is None or o.status == status)
    ]


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(DOMAIN, service, data, blocking=True)


async def test_state_sets_once_with_reason(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [EMPTY])
    assert not _occs(entry, "beispiel_ausraumen")
    await _state(hass, DEVICE, "fertig")
    [occ] = _occs(entry, "beispiel_ausraumen")
    assert occ.reason == "Gerät fertig" and occ.due == "2026-12-19"
    item = next(i for i in entry.runtime_data.board()["items"] if i["id"] == occ.id)
    assert item["reason"] == "Gerät fertig"
    # Noch einmal fertig, ohne dass es ausgeräumt ist: nie doppelt
    await _state(hass, DEVICE, "aus")
    await _state(hass, DEVICE, "fertig")
    assert len(_occs(entry, "beispiel_ausraumen")) == 1


async def test_restart_states_do_not_fire(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [EMPTY])
    await _state(hass, DEVICE, "unavailable")
    await _state(hass, DEVICE, "fertig")
    assert not _occs(entry, "beispiel_ausraumen")


async def test_resolve_and_claim(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [EMPTY])
    resolved = async_capture_events(hass, "hausmanager_task_resolved")
    await _state(hass, DEVICE, "fertig")
    [occ] = _occs(entry, "beispiel_ausraumen")
    await _state(hass, DEVICE, "läuft")
    assert occ.status == "done" and occ.done_by is None and occ.points == 0 and occ.resolved_at
    assert len(resolved) == 1 and resolved[0].data["task_id"] == "beispiel_ausraumen"
    board = entry.runtime_data.board()
    item = next(i for i in board["items"] if i["id"] == occ.id)
    assert item["resolved"] and item["claim_until"]
    await _call(hass, "claim", occurrence_id=occ.id, person="kim")
    assert (occ.done_by, occ.points, occ.done_at) == ("kim", 2, occ.resolved_at)
    assert entry.runtime_data.week_points("kim") == 2
    with pytest.raises(ServiceValidationError):
        await _call(hass, "claim", occurrence_id=occ.id, person="alex")


async def test_claim_only_for_twelve_hours(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [EMPTY])
    await _state(hass, DEVICE, "fertig")
    [occ] = _occs(entry, "beispiel_ausraumen")
    await _call(hass, "resolve", task_id=["beispiel_ausraumen"])
    assert occ.status == "done" and entry.runtime_data.claimable(occ)
    await _tick(hass, freezer, 12 * 3600 + 60)
    assert not entry.runtime_data.claimable(occ)
    with pytest.raises(ServiceValidationError, match="12 Stunden"):
        await _call(hass, "claim", occurrence_id=occ.id, person="kim")


async def test_number_rule_and_minutes(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    threshold = {
        "name": "Beispiel Schwelle",
        "rhythm": "on_demand",
        "duration": 5,
        "rules": [{"effect": "set", "entity": DAYS, "below": 2, "for_minutes": 10}],
    }
    entry = await _setup(hass, freezer, [threshold])
    await _state(hass, DAYS, "1")
    assert not _occs(entry, "beispiel_schwelle")
    await _tick(hass, freezer, 9 * 60)
    assert not _occs(entry, "beispiel_schwelle")
    await _tick(hass, freezer, 2 * 60)
    assert len(_occs(entry, "beispiel_schwelle")) == 1
    # 0 bleibt unter der Schwelle: kein neuer Termin
    await _call(hass, "complete", occurrence_id=_occs(entry, "beispiel_schwelle")[0].id, person="alex")
    await _state(hass, DAYS, "0")
    await _tick(hass, freezer, 11 * 60)
    assert not _occs(entry, "beispiel_schwelle")


async def test_minutes_cancelled_when_state_leaves(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    rule = {"effect": "set", "entity": DEVICE, "to": "fertig", "for_minutes": 3}
    entry = await _setup(hass, freezer, [{**EMPTY, "rules": [rule]}])
    await _state(hass, DEVICE, "fertig")
    await _tick(hass, freezer, 60)
    await _state(hass, DEVICE, "aus")
    await _tick(hass, freezer, 5 * 60)
    assert not _occs(entry, "beispiel_ausraumen")


async def test_follow_up_only_released(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    load = {
        "name": "Beispiel laden",
        "rhythm": "on_demand",
        "duration": 5,
        "then": ["beispiel_weiter"],
        "then_wait": None,
    }
    step = {
        "name": "Beispiel weiter",
        "rhythm": "on_demand",
        "duration": 5,
        "rules": [{"effect": "set", "entity": DEVICE, "to": "fertig"}],
    }
    entry = await _setup(hass, freezer, [step, load])
    await _state(hass, DEVICE, "fertig")
    assert not _occs(entry, "beispiel_weiter", None)  # nichts wartet: nichts entsteht
    await _state(hass, DEVICE, "aus")
    occ = await hass.services.async_call(
        DOMAIN, "trigger", {"task_id": "beispiel_laden"}, blocking=True, return_response=True
    )
    await _call(hass, "complete", occurrence_id=occ["occurrence_id"], person="alex")
    assert len(_occs(entry, "beispiel_weiter", "waiting")) == 1
    await _state(hass, DEVICE, "fertig")
    assert len(_occs(entry, "beispiel_weiter")) == 1


async def test_rule_validation(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _setup(hass, freezer, [EMPTY])
    rule = {"effect": "set", "entity": DEVICE, "to": "fertig"}
    with pytest.raises(ServiceValidationError, match="bei Bedarf"):
        await _call(hass, "set_task", name="Beispiel täglich", rhythm="daily", duration=5, rules=[rule])
    with pytest.raises(ServiceValidationError, match="entweder"):
        await _call(hass, "set_task", task_id="beispiel_ausraumen", rules=[{"effect": "set", "entity": DEVICE}])
    # Auflösen geht auch bei festem Rhythmus
    await _call(
        hass,
        "set_task",
        name="Beispiel täglich",
        rhythm="daily",
        duration=5,
        rules=[{"effect": "resolve", "entity": DAYS, "above": 3}],
    )


async def test_skip_calendar_and_months(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    first = date(2026, 12, 19)
    holiday = CalendarEvent(start=first, end=first + timedelta(days=3), summary="Beispiel frei")
    freezer.move_to(SATURDAY)
    await _calendar(hass, [])
    await hass.data[DATA_COMPONENT].async_add_entities([FakeCalendar(FREE, [holiday])])
    await hass.async_block_till_done()
    tasks = [
        {"name": "Beispiel Werktag", "rhythm": "daily", "duration": 5, "skip_calendar": FREE},
        {"name": "Beispiel Saison", "rhythm": "daily", "duration": 5, "months": [5, 6, 7, 8]},
        {"name": "Beispiel immer", "rhythm": "daily", "duration": 5},
    ]
    entry = await _setup(hass, freezer, tasks)
    assert not _occs(entry, "beispiel_werktag") and not _occs(entry, "beispiel_saison")
    assert len(_occs(entry, "beispiel_immer")) == 1
    manager = entry.runtime_data
    assert not manager.due_on(manager.tasks["beispiel_werktag"], date(2026, 12, 21))
    assert manager.due_on(manager.tasks["beispiel_werktag"], date(2026, 12, 22))
    calendars = {c["id"] for c in manager.catalog()["calendars"]}
    assert FREE in calendars


async def test_suspend_person_moves_work(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    tasks = [
        {"name": "Beispiel gemeinsam", "rhythm": "daily", "duration": 10, "default_assignee": "alex"},
        {"name": "Beispiel nur Alex", "rhythm": "daily", "duration": 10, "eligible": ["alex"]},
    ]
    entry = await _setup(hass, freezer, tasks, options={"auto_assign": True})
    manager = entry.runtime_data
    goal_before = manager.standing("alex")["week_goal"], manager.standing("kim")["week_goal"]
    await _call(hass, "suspend", person="alex", until=date(2026, 12, 21))
    [shared] = _occs(entry, "beispiel_gemeinsam")
    assert shared.assignee == "kim"
    assert not _occs(entry, "beispiel_nur_alex")  # niemand sonst kommt infrage: ruht
    board = manager.board()
    alex = next(p for p in board["persons"] if p["id"] == "alex")
    assert alex["away"] and alex["away_until"] == "2026-12-21"
    assert (manager.standing("alex")["week_goal"], manager.standing("kim")["week_goal"]) == goal_before
    await _call(hass, "resume", person="alex")
    assert len(_occs(entry, "beispiel_nur_alex")) == 1


async def test_suspend_task_until_and_resume(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [{"name": "Beispiel täglich", "rhythm": "daily", "duration": 5}])
    await _call(hass, "suspend", task_id="beispiel_taglich", until=date(2026, 12, 24))
    task = entry.runtime_data.tasks["beispiel_taglich"]
    assert task.start == "2026-12-25" and not _occs(entry, "beispiel_taglich")
    await _call(hass, "resume", task_id="beispiel_taglich")
    assert task.start is None and len(_occs(entry, "beispiel_taglich")) == 1
    await _call(hass, "suspend", task_id="beispiel_taglich")
    assert task.active is False


async def test_household_entity(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    options = {"household_entity": MODE, "household_state": "Urlaub"}
    tasks = [{"name": "Beispiel täglich", "rhythm": "daily", "duration": 10}, EMPTY]
    entry = await _setup(hass, freezer, tasks, options=options)
    manager = entry.runtime_data
    assert len(_occs(entry, "beispiel_taglich")) == 1
    goal = manager.standing("alex")["week_goal"]
    await _state(hass, MODE, "Urlaub")
    assert not _occs(entry, "beispiel_taglich")
    assert manager.board()["household_away"] is True
    # Regeln setzen im Urlaub nichts
    await _state(hass, DEVICE, "fertig")
    assert not _occs(entry, "beispiel_ausraumen")
    # Sa und So der ersten Woche: ein Tag ausgesetzt, das Ziel sinkt anteilig
    assert manager.standing("alex")["week_goal"] < goal
    await _state(hass, MODE, "Abwesend")
    assert len(_occs(entry, "beispiel_taglich")) == 1
    assert manager.board()["household_away"] is False


async def test_household_service_whole_week_is_neutral(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [{"name": "Beispiel täglich", "rhythm": "daily", "duration": 10}])
    manager = entry.runtime_data
    await _call(hass, "suspend", until=date(2026, 12, 27))
    assert not _occs(entry, "beispiel_taglich")
    assert manager.standing("alex")["week_goal"] == 0
    # Nächste Woche plant ohne die ausgesetzten Tage nicht vorab mit
    await _call(hass, "resume")
    assert len(_occs(entry, "beispiel_taglich")) == 1


async def test_claim_over_websocket(hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory) -> None:
    client = await hass_ws_client(hass)  # vor dem Zeitsprung, sonst ist das Token abgelaufen
    entry = await _setup(hass, freezer, [EMPTY])
    await _state(hass, DEVICE, "fertig")
    [occ] = _occs(entry, "beispiel_ausraumen")
    await _state(hass, DEVICE, "läuft")
    await client.send_json_auto_id({"type": "hausmanager/claim", "occurrence_id": occ.id, "person": "alex"})
    msg = await client.receive_json()
    assert msg["success"] and occ.done_by == "alex"
    await client.send_json_auto_id({"type": "hausmanager/claim", "occurrence_id": occ.id, "person": "kim"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "invalid"
