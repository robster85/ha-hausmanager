"""Profil: Verlauf der Wochen, Zähler, Anzeigename und Farbe. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr
MONDAY = datetime(2026, 12, 21, 18, 0)

# Kim hat den halben Anteil: Wochenziel 4 P
SAMPLE = {
    "persons": [
        {"name": "Alex", "calendars": ["calendar.beispiel"], "buffer": 15, "load_keywords": ["Beispiel"]},
        {"name": "Kim", "child": True, "share": 50},
    ],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
        {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat", "eligible": ["kim"]},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5, "icon": "mdi:broom"},
        {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15},
    ],
}
PROFILE_KEYS = {
    "id",
    "name",
    "color",
    "child",
    "person_entity",
    "picture",
    "points",
    "level",
    "stars",
    "stars_total",
    "week_points",
    "week_goal",
    "week_full",
    "week_reached",
    "week_stars",
    "week_percent",
    "bonus_pot",
    "bonus_cap",
    "bonus_capped",
    "gems",
    "gem",
    "gem_list",
    "treasure",
    "season",
    "season_week",
    "season_weeks",
    "history",
    "streak",
    "done",
    "on_time",
    "helped",
    "done_total",
    "show_points",
    "top",
    "prefs_rated",
    "prefs_total",
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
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


async def _new_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime = MONDAY) -> None:
    freezer.move_to(when)
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    await hass.async_block_till_done()


def _profile(entry: MockConfigEntry, person: str) -> dict[str, Any]:
    return next(p for p in entry.runtime_data.profiles()["persons"] if p["id"] == person)


async def _ws(client: Any, **msg: Any) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_profile_counts_what_was_done(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    kim = _profile(entry, "kim")
    assert (kim["done"], kim["on_time"], kim["done_total"], kim["top"], kim["history"], kim["streak"]) == (
        0,
        0,
        0,
        [],
        [],
        0,
    )
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    bedarf = await _bedarf(hass, "kim")
    await _complete(hass, bedarf)
    kim = _profile(entry, "kim")
    assert (kim["done"], kim["on_time"], kim["done_total"], kim["week_points"], kim["week_reached"]) == (
        2,
        2,
        2,
        5,
        True,
    )
    assert kim["top"] == [
        {"task_id": "beispiel_bedarf", "name": "Beispiel Bedarf", "icon": "mdi:broom", "count": 1},
        {"task_id": "beispiel_samstag", "name": "Beispiel Samstag", "icon": None, "count": 1},
    ]

    # Rückgängig nimmt auch die Zähler zurück
    await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": bedarf}, blocking=True)
    await hass.async_block_till_done()
    kim = _profile(entry, "kim")
    assert (kim["done"], kim["on_time"], [t["task_id"] for t in kim["top"]]) == (1, 1, ["beispiel_samstag"])
    await _complete(hass, bedarf)

    # Erst am Sonntag erledigt, was am Samstag fällig war: zählt, aber nicht als pünktlich
    freezer.move_to(SATURDAY + timedelta(days=1))
    await _complete(hass, _open(entry, "beispiel_taglich").id, "alex")
    alex = _profile(entry, "alex")
    assert (alex["done"], alex["on_time"]) == (1, 0)

    # Die Woche endet: Verlauf und Serie
    await _new_week(hass, freezer)
    kim = _profile(entry, "kim")
    assert kim["history"] == [
        {"week": "2026-12-14", "points": 5, "goal": 4, "full": 4, "reached": True, "stars": 1},
    ]
    assert (kim["streak"], kim["stars"], kim["week_points"]) == (1, 1, 0)
    alex = _profile(entry, "alex")
    assert (alex["history"][0]["points"], alex["history"][0]["reached"], alex["streak"]) == (2, False, 0)

    # Übersteht einen Neustart
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    kim = _profile(entry, "kim")
    assert (kim["done"], kim["streak"], len(kim["history"])) == (2, 1, 1)


async def test_season_end_restarts_the_counters(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    manager.season_week = 25
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    await _complete(hass, await _bedarf(hass, "kim"))
    await _new_week(hass, freezer)
    assert (manager.season, manager.season_week) == (2, 0)
    kim = _profile(entry, "kim")
    # Neue Saison: Verlauf und Zähler beginnen neu, die Serie läuft weiter, erledigt insgesamt bleibt
    assert (kim["done"], kim["top"], kim["history"], kim["streak"], kim["done_total"]) == (0, [], [], 1, 2)
    assert len(manager.persons["kim"].history) == 1


async def test_counters_are_filled_from_stored_tasks(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    await _complete(hass, await _bedarf(hass, "kim"))
    manager = entry.runtime_data
    # Wie Daten aus 0.9: keine Zähler, die Termine haben kein „pünktlich“
    for person in manager.persons.values():
        person.stats = {}
    for occ in manager.occurrences.values():
        occ.on_time = None
    await manager.async_save()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    kim = _profile(entry, "kim")
    assert (kim["done"], kim["on_time"], len(kim["top"])) == (2, 2, 2)
    assert all(o.on_time for o in entry.runtime_data.occurrences.values() if o.status == "done")


async def test_profiles_for_everyone_without_private_settings(
    hass: HomeAssistant,
    hass_ws_client: Any,
    hass_read_only_access_token: str,
    freezer: FrozenDateTimeFactory,
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    await hass.services.async_call(
        DOMAIN, "set_preference", {"person": "kim", "task_id": "beispiel_taglich", "preference": "like"}, blocking=True
    )

    result = await _ws(client, type="hausmanager/profiles/subscribe")
    assert result["success"]
    event = (await client.receive_json())["event"]
    assert (event["loaded"], event["season"], event["season_week"], event["week"]) == (True, 1, 1, "2026-12-14")
    persons = {p["id"]: p for p in event["persons"]}
    assert set(persons) == {"alex", "kim"}
    assert set(persons["alex"]) == PROFILE_KEYS
    assert (persons["kim"]["prefs_rated"], persons["kim"]["prefs_total"]) >= (1, 1)
    text = str(event)
    for secret in ("calendar.beispiel", "share", "buffer", "keyword", "load_", 'prefs": {', "like"):
        assert secret not in text, secret

    # Nach einer Änderung kommt der neue Stand
    await _complete(hass, _open(entry, "beispiel_samstag").id)
    event = (await client.receive_json())["event"]
    assert next(p for p in event["persons"] if p["id"] == "kim")["done"] == 1


async def test_everyone_can_change_name_and_color(
    hass: HomeAssistant,
    hass_ws_client: Any,
    hass_read_only_access_token: str,
    freezer: FrozenDateTimeFactory,
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data

    result = await _ws(client, type="hausmanager/profile/update", person_id="kim", color="#2b8a3e")
    assert result["success"]
    assert result["result"] == {"person_id": "kim", "name": "Kim", "color": "#2b8a3e", "show_points": True}
    assert manager.persons["kim"].color == "#2b8a3e"

    result = await _ws(client, type="hausmanager/profile/update", person_id="kim", name="  Kimi ")
    assert (result["success"], result["result"]["name"]) == (True, "Kimi")
    await _settle(hass, freezer)
    assert entry.runtime_data.persons["kim"].name == "Kimi"
    assert hass.states.get("todo.hausmanager_kim").name == "Hausmanager Kimi"  # die ID bleibt

    # Anteil und Kalender gehen hierüber nicht
    for bad in (
        {"person_id": "kim", "color": "rot"},
        {"person_id": "kim", "name": ""},
        {"person_id": "kim", "share": 100},
    ):
        result = await _ws(client, type="hausmanager/profile/update", **bad)
        assert (result["success"], result["error"]["code"]) == (False, "invalid_format"), bad
    for bad in ({"person_id": "niemand", "color": "#000000"}, {"person_id": "kim", "name": "   "}):
        result = await _ws(client, type="hausmanager/profile/update", **bad)
        assert (result["success"], result["error"]["code"]) == (False, "invalid"), bad
    assert entry.runtime_data.persons["kim"].share == 50
