"""Wochenziel, Sterne, Bonustopf, Saison und Familienliste. Alle Personen und Aufgaben sind erfunden."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed

DOMAIN = "hausmanager"
COMPLETED = "hausmanager_task_completed"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr
MONDAY = datetime(2026, 12, 21, 18, 0)

# Samstag und Sonntag: täglich 2 × 2 P, Samstag 4 P, monatlich 3 P = 11 P Wochenarbeit,
# bei gleichen Anteilen je 6 P voller Anteil, Wochenziel 5 P, Bonus höchstens 3 P
SAMPLE = {
    "persons": [{"name": "Alex"}, {"name": "Kim", "child": True}],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
        {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat", "eligible": ["kim"]},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5},
        {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15},
    ],
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Die verzögerte Neuladung nach Änderungen an Personen/Knöpfen abwarten."""
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


def _open(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


async def _complete(hass: HomeAssistant, occ_id: str, person: str | None = None) -> None:
    data = {"occurrence_id": occ_id} | ({"person": person} if person else {})
    await hass.services.async_call(DOMAIN, "complete", data, blocking=True)
    await hass.async_block_till_done()


async def _bedarf(hass: HomeAssistant, person: str) -> str:
    result = await hass.services.async_call(
        DOMAIN, "trigger", {"task_id": "beispiel_bedarf", "person": person}, blocking=True, return_response=True
    )
    return result["occurrence_id"]


def _standing(hass: HomeAssistant, person: str) -> dict[str, Any]:
    return dict(hass.states.get(f"sensor.hausmanager_{person}_punkte").attributes)


async def _items(hass: HomeAssistant, todo: str) -> dict[str, str]:
    entity_id = f"todo.hausmanager_{todo}"
    result = await hass.services.async_call(
        "todo", "get_items", {}, target={"entity_id": entity_id}, blocking=True, return_response=True
    )
    return {item["uid"]: item["status"] for item in result[entity_id]["items"]}


async def _new_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime = MONDAY) -> None:
    freezer.move_to(when)
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    await hass.async_block_till_done()


async def test_weekly_goal_gives_a_star(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    # Gezählt wird ab dem ersten Tag, also nur Samstag und Sonntag
    assert manager.plan == {
        "week": "2026-12-14",
        "rules": 2,
        "total": 11,
        "first": "2026-12-19",
        "away": 0,
        "targets": {"alex": [6, 5, 3], "kim": [6, 5, 3]},
    }
    kim = _standing(hass, "kim")
    assert (kim["week_points"], kim["week_goal"], kim["week_full"], kim["bonus_cap"]) == (0, 5, 6, 3)
    assert (kim["stars"], kim["level"], kim["gem"], kim["season"], kim["season_week"], kim["season_weeks"]) == (
        0,
        1,
        None,
        1,
        1,
        26,
    )
    events = async_capture_events(hass, COMPLETED)

    # Eigene Liste leer: Feuerwerk für den Tag, aber 4 von 5 Punkten sind noch kein Stern
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    first = events[-1].data
    assert (first["week_points"], first["reached"], first["day_done"], first["fireworks"]) == (4, False, True, True)

    await _complete(hass, await _bedarf(hass, "kim"))
    last = events[-1].data
    assert (last["week_points"], last["goal"], last["reached"], last["stars"], last["fireworks"]) == (
        5,
        5,
        True,
        1,
        True,
    )
    assert (last["bonus_star"], last["level"], last["level_up"], last["gems"]) == (False, 1, False, [])
    kim = _standing(hass, "kim")
    assert (kim["week_reached"], kim["week_stars"], kim["stars"], kim["stars_total"]) == (True, 1, 1, 1)
    assert hass.states.get("sensor.hausmanager_kim_punkte").state == "5"


async def test_family_task_moves_to_whoever_did_it(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    events = async_capture_events(hass, COMPLETED)
    occ = _open(entry, "beispiel_taglich")
    monthly = _open(entry, "beispiel_monatlich")
    assert await _items(hass, "familie") == {occ.id: "needs_action", monthly.id: "needs_action"}

    await _complete(hass, occ.id, "alex")
    assert (occ.assignee, occ.from_family, occ.done_by, occ.points) == ("alex", True, "alex", 2)
    assert await _items(hass, "familie") == {monthly.id: "needs_action"}  # nie Erledigtes für alle
    assert (await _items(hass, "alex"))[occ.id] == "completed"
    assert (events[-1].data["from_family"], events[-1].data["day_done"]) == (True, False)

    # Rückgängig: wieder für alle offen, die Punkte sind weg
    await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": occ.id}, blocking=True)
    await hass.async_block_till_done()
    assert (occ.assignee, occ.from_family, occ.status) == (None, False, "open")
    assert await _items(hass, "familie") == {occ.id: "needs_action", monthly.id: "needs_action"}
    assert await _items(hass, "alex") == {}
    assert hass.states.get("sensor.hausmanager_alex_punkte").state == "0"

    # Ohne Person abgehakt: verschwindet von der Familienliste, ohne Punkte
    await hass.services.async_call(
        "todo",
        "update_item",
        {"item": occ.id, "status": "completed"},
        target={"entity_id": "todo.hausmanager_familie"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert (occ.status, occ.done_by, occ.assignee, occ.points) == ("done", None, None, 0)
    assert await _items(hass, "familie") == {monthly.id: "needs_action"}


async def test_bonus_pot_gives_a_bonus_star(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    entry.runtime_data.persons["kim"].pot = 2  # aus früheren Wochen
    events = async_capture_events(hass, COMPLETED)

    await _complete(hass, _open(entry, "beispiel_samstag").id)  # 4 P
    await _complete(hass, _open(entry, "beispiel_taglich").id, "kim")  # 6 P: Ziel, aber noch kein Bonus
    assert (events[-1].data["reached"], events[-1].data["bonus_pot"], _standing(hass, "kim")["bonus_capped"]) == (
        True,
        2,
        False,
    )
    # 9 P: 3 über dem vollen Anteil, mehr zählt diese Woche nicht. 2 + 3 = ein Wochenziel im Topf
    await _complete(hass, _open(entry, "beispiel_monatlich").id, "kim")
    last = events[-1].data
    assert (last["reached"], last["bonus_star"], last["bonus_pot"], last["stars"], last["fireworks"]) == (
        False,
        True,
        0,
        2,
        True,
    )
    assert (last["level"], last["level_up"]) == (2, True)
    kim = _standing(hass, "kim")
    assert (kim["week_stars"], kim["bonus_pot"], kim["bonus_capped"], kim["level"]) == (2, 0, True, 2)


async def test_week_end_banks_stars(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    await _complete(hass, await _bedarf(hass, "kim"))

    await _new_week(hass, freezer)
    manager = entry.runtime_data
    kim, alex = manager.persons["kim"], manager.persons["alex"]
    assert (manager.closed_week, manager.season, manager.season_week) == ("2026-12-14", 1, 1)
    assert (kim.stars, kim.season_stars, kim.pot, alex.stars) == (1, 1, 0, 0)
    standing = _standing(hass, "kim")
    assert (standing["stars"], standing["week_points"], standing["week_reached"], standing["season_week"]) == (
        1,
        0,
        False,
        2,
    )
    # Neue Woche: 7 × 2 + 4 + 3 (monatlich noch offen) + Bedarf (1 P in 2 Tagen, geteilt durch mindestens 7 Tage,
    # mal 7 Tage = 1) = 22
    assert manager.plan == {
        "week": "2026-12-21",
        "rules": 2,
        "total": 22,
        "first": "2026-12-21",
        "away": 0,
        "targets": {"alex": [11, 10, 5], "kim": [11, 10, 5]},
    }

    # Unter der Woche bleibt das Ziel, auch wenn eine Aufgabe dazukommt
    await hass.services.async_call(
        DOMAIN,
        "set_task",
        {"name": "Beispiel neu", "rhythm": "daily", "duration": 30},
        blocking=True,
        return_response=True,
    )
    await _new_week(hass, freezer, MONDAY + timedelta(days=1))
    assert manager.plan["total"] == 22

    # Der Stand übersteht einen Neustart
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert (manager.closed_week, manager.season_week, manager.plan["week"]) == ("2026-12-14", 1, "2026-12-21")
    assert (manager.persons["kim"].stars, manager.persons["kim"].season_stars) == (1, 1)


async def test_season_end_fills_the_treasure(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    manager.season_week = 25
    kim = manager.persons["kim"]
    kim.stars, kim.season_stars, kim.pot = 23, 23, 4
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    await _complete(hass, await _bedarf(hass, "kim"))
    assert _standing(hass, "kim")["gem"] == "Amethyst"  # 24 Sterne in dieser Saison

    await _new_week(hass, freezer)
    assert (manager.season, manager.season_week) == (2, 0)
    assert (kim.stars, kim.season_stars, kim.pot, kim.treasure) == (24, 0, 0, [4])
    assert manager.persons["alex"].treasure == [0]
    standing = _standing(hass, "kim")
    assert (standing["treasure"], standing["gems"], standing["gem"], standing["stars"]) == (["Amethyst"], 0, None, 0)
    assert (standing["stars_total"], standing["level"], standing["season"], standing["season_week"]) == (24, 6, 2, 1)
    assert _standing(hass, "alex")["treasure"] == []


async def test_week_without_work_does_not_count(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    paused = [{"id": t, "active": False} for t in manager.tasks]
    await hass.services.async_call(DOMAIN, "import_data", {"tasks": paused}, blocking=True, return_response=True)
    await _settle(hass, freezer)
    manager = entry.runtime_data

    await _new_week(hass, freezer)  # die Woche mit Arbeit zählt, auch ohne Stern
    assert (manager.season_week, manager.plan["total"]) == (1, 0)
    await _new_week(hass, freezer, MONDAY + timedelta(days=7))  # die Woche ohne Arbeit nicht
    assert (manager.closed_week, manager.season_week) == ("2026-12-21", 1)

    # Am Samstag wieder aktiv: eine Woche ohne Arbeit wird beim nächsten Tagesplan neu gerechnet, ab diesem Tag
    freezer.move_to(MONDAY + timedelta(days=12))
    active = [{"id": t, "active": True} for t in manager.tasks]
    await hass.services.async_call(DOMAIN, "import_data", {"tasks": active}, blocking=True, return_response=True)
    await _settle(hass, freezer)
    await _new_week(hass, freezer, MONDAY + timedelta(days=12, seconds=10))
    plan = entry.runtime_data.plan
    assert (plan["week"], plan["total"]) == ("2026-12-28", 11)


async def test_start_date_delays_a_task(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    result = await hass.services.async_call(
        DOMAIN,
        "set_task",
        {"name": "Beispiel später", "rhythm": "monthly", "duration": 30, "start": "2026-12-21"},
        blocking=True,
        return_response=True,
    )
    task = manager.tasks[result["task_id"]]
    assert task.start == "2026-12-21"
    assert await manager.async_generate(date(2026, 12, 20)) == 0
    assert await manager.async_generate(date(2026, 12, 21)) == 1

    await hass.services.async_call(
        DOMAIN, "set_task", {"task_id": task.id, "start": None}, blocking=True, return_response=True
    )
    assert manager.tasks[task.id].start is None
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "set_task", {"task_id": task.id, "start": "morgen"}, blocking=True, return_response=True
        )


async def test_on_demand_work_counts_with_its_average(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occurrence = type(_open(entry, "beispiel_taglich"))
    # In den 14 Tagen vor Montag fiel „bei Bedarf“ 10-mal an (je 1 P), einmal davon übersprungen
    for i in range(10):
        due = (date(2026, 12, 7) + timedelta(days=i)).isoformat()
        occ = occurrence(task_id="beispiel_bedarf", due=due, status="skipped" if i == 0 else "done", done_at=due)
        manager.occurrences[occ.id] = occ

    await _new_week(hass, freezer)
    # 7 × 2 + 4 + 3 (monatlich offen) = 21, dazu 9 P in 14 Tagen → 4,5 P pro Woche → 5
    assert manager.plan["total"] == 26
