"""Faire Punkte: Gewicht je Aufgabe, Anteil nach Alter, Familienstern, Übernommenes, Ausblenden.

Alle Personen, Geburtstage und Aufgaben sind erfunden.
"""

from dataclasses import astuple
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events, async_fire_time_changed

from custom_components.hausmanager.models import targets_for

DOMAIN = "hausmanager"
COMPLETED = "hausmanager_task_completed"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr
MONDAY = datetime(2026, 12, 21, 18, 0)

# Samstag und Sonntag: täglich 2 × 2 P, Samstag 4 P, monatlich 3 P = 11 P Wochenarbeit
TASKS = [
    {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
    {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat"},
    {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5},
    {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15},
]
PERSONS = [{"name": "Alex"}, {"name": "Kim", "child": True}]


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    persons: list[dict[str, Any]] = PERSONS,
    tasks: list[dict[str, Any]] = TASKS,
) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "import_data", {"persons": persons, "tasks": tasks}, blocking=True, return_response=True
    )
    await _settle(hass, freezer)
    return entry


def _open(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


async def _complete(hass: HomeAssistant, occ_id: str, person: str | None = None) -> None:
    data = {"occurrence_id": occ_id} | ({"person": person} if person else {})
    await hass.services.async_call(DOMAIN, "complete", data, blocking=True)
    await hass.async_block_till_done()


async def _undo(hass: HomeAssistant, occ_id: str) -> None:
    await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": occ_id}, blocking=True)
    await hass.async_block_till_done()


async def _bedarf(hass: HomeAssistant, person: str) -> str:
    result = await hass.services.async_call(
        DOMAIN, "trigger", {"task_id": "beispiel_bedarf", "person": person}, blocking=True, return_response=True
    )
    return result["occurrence_id"]


async def _set_task(hass: HomeAssistant, **fields: Any) -> None:
    await hass.services.async_call(DOMAIN, "set_task", fields, blocking=True, return_response=True)
    await hass.async_block_till_done()


async def _set_person(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **fields: Any) -> None:
    await hass.services.async_call(DOMAIN, "set_person", fields, blocking=True, return_response=True)
    await _settle(hass, freezer)


async def _new_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime = MONDAY) -> None:
    freezer.move_to(when)
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    await hass.async_block_till_done()


def _board_person(entry: MockConfigEntry, person: str) -> dict[str, Any]:
    return next(p for p in entry.runtime_data.board()["persons"] if p["id"] == person)


async def test_points_follow_the_weight_of_a_task(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    own = {
        "name": "Beispiel eigen",
        "rhythm": "weekly",
        "duration": 20,
        "weekday": "sat",
        "default_assignee": "kim",
        "own_duty": True,
        "point_weight": "none",
        "thanks": "  Danke fürs Beispiel!  ",
    }
    entry = await _setup(hass, freezer, tasks=[*TASKS, own])
    manager = entry.runtime_data
    task = manager.tasks["beispiel_eigen"]
    assert (task.point_weight, task.thanks) == ("none", "Danke fürs Beispiel!")

    # Ohne Punkte zählt die eigene Pflicht nicht ins Ziel und bringt nichts, wird aber gezählt
    assert manager.score("kim").full == 6
    occ = _open(entry, "beispiel_eigen")
    assert occ.assignee == "kim"
    events = async_capture_events(hass, COMPLETED)
    await _complete(hass, occ.id)
    assert (occ.points, manager.week_points("kim", date(2026, 12, 14)), manager.persons["kim"].stats["done"]) == (
        0,
        0,
        1,
    )
    assert (events[-1].data["points"], events[-1].data["thanks"]) == (0, "Danke fürs Beispiel!")

    # Voll: dieselbe Pflicht hebt Kims Ziel um ihre 4 P
    await _set_task(hass, task_id="beispiel_eigen", point_weight="full")
    assert manager.score("kim").full == 10

    # Halb: 10 Minuten zählen wie 5, also 1 P statt 2
    await _set_task(hass, task_id="beispiel_taglich", point_weight="half")
    daily = _open(entry, "beispiel_taglich")
    await _complete(hass, daily.id, "alex")
    assert daily.points == 1
    assert next(t for t in manager.catalog()["tasks"] if t["id"] == "beispiel_taglich")["points"] == 1

    # Den Danke-Satz kann man wieder leeren
    await _set_task(hass, task_id="beispiel_eigen", thanks="   ")
    assert manager.tasks["beispiel_eigen"].thanks is None


async def test_share_follows_the_age_of_a_child(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    persons = [
        {"name": "Alex"},
        {"name": "Kim", "child": True, "birthday": "2014-05-03"},
        {"name": "Jo", "child": True, "birthday": "2019-03-11", "share": 90},
        {"name": "Sam", "child": True, "share": 30},
    ]
    tasks = [{"name": "Beispiel täglich", "rhythm": "daily", "duration": 60}]  # 12 P am Tag
    entry = await _setup(hass, freezer, persons=persons, tasks=tasks)
    manager = entry.runtime_data
    p = manager.persons
    today = date(2026, 12, 19)

    # Mit Geburtstag gilt die Alterstabelle (Anteil von Hand wird dann nicht genutzt), ohne der eigene Anteil
    assert [manager.share_of(p[pid], today) for pid in ("alex", "kim", "jo", "sam")] == [100, 40, 20, 30]
    board = manager.board()
    assert board["age_rule"] is True
    assert "2014" not in str(board)  # Geburtstage bleiben im Backend
    total = manager.plan["total"]
    assert total == 24
    assert manager.plan["targets"]["kim"] == list(astuple(targets_for(total, 40, 190)))
    assert manager.plan["targets"]["jo"] == list(astuple(targets_for(total, 20, 190)))

    # Am Geburtstag rückt Jo eine Stufe weiter; in der Woche zählt der Durchschnitt der Tage
    assert manager.share_of(p["jo"], date(2027, 3, 10)) == 20
    assert manager.share_of(p["jo"], date(2027, 3, 11)) == 25
    shares = await manager._async_plan_shares(date(2027, 3, 8), date(2027, 3, 14))
    assert shares["jo"] == pytest.approx((3 * 20 + 4 * 25) / 7)

    # Zu- oder Abschlag, z. B. für lange Wege
    await _set_person(hass, freezer, person_id="kim", name="Kim", child=True, share_offset=-5)
    assert (p["kim"].birthday, p["kim"].share_offset, manager.share_of(p["kim"], today)) == ("2014-05-03", -5, 35)

    # Ohne Kind-Haken gilt der eigene Anteil
    await _set_person(hass, freezer, person_id="kim", name="Kim", child=False)
    assert manager.share_of(p["kim"], today) == 100

    # Die Tabelle lässt sich in den Einstellungen ändern; Unsinn wird mit Hinweis abgefangen
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"auto_assign": False, "age_shares": "6:10, acht:35"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"age_shares": "invalid"}
    assert "acht:35" in result["description_placeholders"]["error"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"auto_assign": False, "age_shares": "8:35; 6:10"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert manager.age_shares == ((6, 10), (8, 35))
    assert manager.share_of(manager.persons["jo"], today) == 10


async def test_birthday_in_the_person_form(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "person_edit"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"person_id": "kim"})
    assert result["step_id"] == "person_form"
    fields = {str(key) for key in result["data_schema"].schema}
    assert {"birthday", "share_offset", "show_points"} <= fields
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Kim", "child": True, "birthday": "2016-03-01", "share_offset": 5, "show_points": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    kim = entry.runtime_data.persons["kim"]
    assert (kim.birthday, kim.share_offset, kim.show_points) == ("2016-03-01", 5, False)
    assert entry.runtime_data.share_of(kim, date(2026, 12, 19)) == 30 + 5


async def test_family_star_is_recognition_only(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    persons = [{"name": "Alex"}, {"name": "Kim", "child": True}, {"name": "Jo", "child": True}]
    entry = await _setup(hass, freezer, persons=persons)
    manager = entry.runtime_data
    family = manager.board()["family"]
    goal = family["goal"]
    assert goal == sum(manager.score(pid).goal for pid in ("alex", "kim", "jo"))
    assert (family["points"], family["reached"], family["stars"]) == (0, False, 0)
    # Keine Belohnung: niemand sucht etwas aus, keine Erlebnisse
    assert not {"chooser", "chooser_name", "experiences"} & set(family)

    # Wer wie viel macht, ist egal: zusammen muss die Woche geschafft sein
    for _ in range(goal):
        await _complete(hass, await _bedarf(hass, "alex"))
    family = manager.board()["family"]
    assert (family["points"], family["percent"], family["reached"]) == (goal, 100, True)

    await _new_week(hass, freezer)
    assert (manager.family_stars, manager.family_stars_total) == (1, 1)
    family = manager.board()["family"]
    assert family["last"] == {
        "week": "2026-12-14",
        "points": goal,
        "goal": goal,
        "reached": True,
    }
    assert (family["stars"], family["points"]) == (1, 0)

    # Eine Woche ohne genug: kein Stern
    await _new_week(hass, freezer, MONDAY + timedelta(days=7))
    assert manager.family_stars == 1
    assert manager.family_last["reached"] is False

    # Übersteht einen Neustart
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    assert (manager.family_stars, manager.family_stars_total) == (1, 1)
    exported = await hass.services.async_call(DOMAIN, "export_data", {}, blocking=True, return_response=True)
    assert exported["family"]["stars"] == 1


async def test_new_season_on_demand(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    kim = manager.persons["kim"]
    kim.stars, kim.season_stars, kim.pot = 8, 8, 3
    manager.family_stars, manager.family_stars_total = 2, 2

    await hass.services.async_call(DOMAIN, "new_season", {}, blocking=True)
    await hass.async_block_till_done()
    assert (manager.season, manager.season_week) == (2, 0)
    assert (kim.stars, kim.season_stars, kim.pot, kim.treasure) == (8, 0, 0, [1])
    assert (manager.family_stars, manager.family_stars_total) == (0, 2)
    assert manager.standing("kim")["level"] > 1  # Level bleibt


async def test_taking_over_counts_and_thanks(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    await _set_task(hass, task_id="beispiel_taglich", thanks="Danke, Beispiel!")
    events = async_capture_events(hass, COMPLETED)

    # Für Alex eingeplant, Kim macht es
    occ = _open(entry, "beispiel_taglich")
    await hass.services.async_call(DOMAIN, "assign", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)
    await _complete(hass, occ.id, "kim")
    data = events[-1].data
    assert (data["person"], data["helped_for"], data["thanks"]) == ("kim", "alex", "Danke, Beispiel!")
    assert (manager.persons["kim"].stats["helped"], manager.persons["alex"].stats["helped"]) == (1, 0)
    assert next(p for p in manager.profiles()["persons"] if p["id"] == "kim")["helped"] == 1

    await _undo(hass, occ.id)
    assert manager.persons["kim"].stats["helped"] == 0

    # Aus der Familienliste genommen ist kein Übernehmen
    monthly = _open(entry, "beispiel_monatlich")
    assert monthly.assignee is None
    await _complete(hass, monthly.id, "kim")
    assert (events[-1].data["helped_for"], events[-1].data["thanks"]) == (None, None)
    assert manager.persons["kim"].stats["helped"] == 0


async def test_points_can_be_hidden_per_person(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_ws_client: Any, hass_read_only_access_token: str
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    assert _board_person(entry, "kim")["show_points"] is True
    await client.send_json_auto_id({"type": "hausmanager/profile/update", "person_id": "kim", "show_points": False})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["show_points"] is False
    await hass.async_block_till_done()
    assert _board_person(entry, "kim")["show_points"] is False
    # Gezählt wird weiter, nur die Anzeige ist aus
    await _complete(hass, await _bedarf(hass, "kim"))
    assert _board_person(entry, "kim")["week_points"] == 1


async def test_plan_from_older_rules_is_recalculated(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    expected = dict(manager.plan)
    # Wie ein Plan aus 0.10: ohne „rules“ und mit Zielen nach dem alten Anteil
    manager.plan = {"week": "2026-12-14", "total": 11, "targets": {"alex": [9, 8, 4], "kim": [2, 2, 1]}}
    assert manager.score("kim").full == 6  # ein alter Plan zählt schon nicht mehr

    # Am Sonntag neu gerechnet, aber für die ganze Woche (ab Beginn der Zählung), nicht erst ab heute
    freezer.move_to(SATURDAY + timedelta(days=1))
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    await hass.async_block_till_done()
    assert manager.plan == expected


async def test_old_experiences_are_removed_on_start(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    # Ältere Versionen hatten eine Liste von Erlebnissen als Belohnung: sie fällt beim Start weg
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(
        domain=DOMAIN, title="Hausmanager", data={}, options={"auto_assign": False, "experiences": ["Beispiel"]}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.options == {"auto_assign": False}
