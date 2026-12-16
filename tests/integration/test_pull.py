"""Vorschau auf die nächsten Tage und „Heute vorziehen“. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # morgen Sonntag, übermorgen Montag

SAMPLE = {
    "persons": [{"name": "Alex"}, {"name": "Kim", "child": True, "color": "#ff9800", "share": 50}],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
        {"name": "Beispiel Sonntag", "rhythm": "weekly", "duration": 20, "weekday": "sun", "eligible": ["kim"]},
        {"name": "Beispiel Montag", "rhythm": "weekly", "duration": 15, "icon": "mdi:flower"},
        {"name": "Beispiel Mittwoch", "rhythm": "weekly", "duration": 5, "weekday": "wed"},
        {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15, "start": "2026-12-20"},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5},
        {"name": "Beispiel pausiert", "rhythm": "weekly", "duration": 5, "weekday": "sun", "active": False},
    ],
}

PREVIEW_KEYS = {
    "task_id",
    "name",
    "category",
    "icon",
    "duration",
    "points",
    "time_of_day",
    "assignee",
    "occurrence_id",
    "postponed",
    "daily",
    "pullable",
    "candidates",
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


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    response = await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=service in ("pull", "generate")
    )
    await hass.async_block_till_done()
    return response


def _open(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


def _preview(entry: MockConfigEntry) -> dict[str, dict[str, dict[str, Any]]]:
    return {day["date"]: {t["task_id"]: t for t in day["tasks"]} for day in entry.runtime_data.board()["upcoming"]}


async def test_preview_of_tomorrow_and_the_day_after(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    preview = _preview(entry)

    assert list(preview) == ["2026-12-20", "2026-12-21"]
    # Was heute noch offen ist (täglich), bleibt heute und fehlt in der Vorschau. Monatlich nur am ersten Tag.
    assert set(preview["2026-12-20"]) == {"beispiel_sonntag", "beispiel_monatlich"}
    assert set(preview["2026-12-21"]) == {"beispiel_montag"}
    assert all(set(t) == PREVIEW_KEYS for day in preview.values() for t in day.values())

    sunday = preview["2026-12-20"]["beispiel_sonntag"]
    assert (sunday["assignee"], sunday["candidates"], sunday["pullable"], sunday["occurrence_id"]) == (
        "kim",
        ["kim"],
        True,
        None,
    )
    monday = preview["2026-12-21"]["beispiel_montag"]
    assert (monday["assignee"], monday["candidates"], monday["icon"], monday["points"]) == (
        None,
        ["alex", "kim"],
        "mdi:flower",
        3,
    )

    # Ist das Tägliche erledigt, steht es an beiden Tagen an, lässt sich aber nicht vorziehen
    await _call(hass, "complete", occurrence_id=_open(entry, "beispiel_taglich").id, person="alex")
    preview = _preview(entry)
    for day in ("2026-12-20", "2026-12-21"):
        daily = preview[day]["beispiel_taglich"]
        assert (daily["daily"], daily["pullable"], daily["postponed"]) == (True, False, False)


async def test_pull_does_it_today_and_not_again(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data

    response = await _call(hass, "pull", task_id="beispiel_sonntag", day="2026-12-20", person="kim")
    occ = manager.occurrences[response["occurrence_id"]]
    assert response["pulled_from"] == "2026-12-20"
    assert (occ.due, occ.assignee, occ.manual, occ.pulled_from) == ("2026-12-19", "kim", True, "2026-12-20")
    item = next(i for i in manager.board()["items"] if i["id"] == occ.id)
    assert (item["late"], item["pulled_from"], item["assignee"]) == (0, "2026-12-20", "kim")
    assert "beispiel_sonntag" not in _preview(entry)["2026-12-20"]

    # Zählt für heute
    await _call(hass, "complete", occurrence_id=occ.id)
    assert manager.week_points("kim") == 4
    assert "beispiel_sonntag" not in _preview(entry)["2026-12-20"]

    # Am eigentlichen Tag kommt sie nicht noch einmal, eine Woche später wieder
    freezer.move_to(datetime(2026, 12, 20, 8, 0))
    await _call(hass, "generate")
    assert [o.id for o in manager.occurrences.values() if o.task_id == "beispiel_sonntag"] == [occ.id]
    freezer.move_to(datetime(2026, 12, 27, 8, 0))
    await _call(hass, "generate")
    assert _open(entry, "beispiel_sonntag").due == "2026-12-27"


async def test_undo_pull_puts_it_back(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data

    # Ohne Tag: der nächste, an dem sie ansteht. Ohne Person: feste Zuständigkeit, sonst für alle
    response = await _call(hass, "pull", task_id="beispiel_montag")
    occ = manager.occurrences[response["occurrence_id"]]
    assert (occ.pulled_from, occ.assignee, occ.manual) == ("2026-12-21", None, False)
    assert "beispiel_montag" not in _preview(entry)["2026-12-21"]

    # Erledigt und zurückgenommen bleibt sie heute offen, ein zweites Rückgängig gibt sie an ihren Tag zurück
    await _call(hass, "complete", occurrence_id=occ.id, person="alex")
    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.status, occ.assignee) == ("open", None)
    await _call(hass, "undo", occurrence_id=occ.id)
    assert occ.id not in manager.occurrences
    assert "beispiel_montag" in _preview(entry)["2026-12-21"]

    # Am Montag entsteht sie dann ganz normal
    freezer.move_to(datetime(2026, 12, 21, 8, 0))
    await _call(hass, "generate")
    assert _open(entry, "beispiel_montag").due == "2026-12-21"


async def test_pull_back_what_was_postponed(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_taglich")
    assignee = occ.assignee

    # Auf morgen geschoben: steht morgen in der Vorschau, mit Termin
    await _call(hass, "postpone", occurrence_id=occ.id, days=1)
    shown = _preview(entry)["2026-12-20"]["beispiel_taglich"]
    assert (shown["occurrence_id"], shown["postponed"], shown["pullable"]) == (occ.id, True, True)
    assert "beispiel_taglich" not in _preview(entry)["2026-12-21"]

    response = await _call(hass, "pull", task_id="beispiel_taglich", day="2026-12-20", person="alex")
    assert response["occurrence_id"] == occ.id
    assert (occ.due, occ.prev_due, occ.assignee, occ.manual, occ.postponed) == (
        "2026-12-19",
        None,
        "alex",
        True,
        1,
    )
    assert "beispiel_taglich" not in _preview(entry)["2026-12-20"]

    # Rückgängig in umgekehrter Reihenfolge: erst das Vorziehen, dann das Aufschieben
    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.due, occ.prev_due, occ.assignee, occ.manual, occ.pulled_from, occ.pull_prev) == (
        "2026-12-20",
        "2026-12-19",
        assignee,
        False,
        None,
        None,
    )
    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.due, occ.postponed) == ("2026-12-19", 0)


async def test_pulled_then_postponed(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ_id = (await _call(hass, "pull", task_id="beispiel_sonntag", person="kim"))["occurrence_id"]
    occ = manager.occurrences[occ_id]

    # Doch auf morgen: steht dann wieder morgen, als derselbe Termin
    await _call(hass, "postpone", occurrence_id=occ.id, days=1)
    assert _preview(entry)["2026-12-20"]["beispiel_sonntag"]["occurrence_id"] == occ.id
    freezer.move_to(datetime(2026, 12, 20, 8, 0))
    await _call(hass, "generate")
    assert [o.id for o in manager.occurrences.values() if o.task_id == "beispiel_sonntag"] == [occ.id]
    assert occ.due == "2026-12-20"


async def test_pulled_and_left_open(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ_id = (await _call(hass, "pull", task_id="beispiel_sonntag", person="kim"))["occurrence_id"]

    # Heute nicht geschafft: am eigentlichen Tag steht sie ganz normal an, nicht als überfällig
    freezer.move_to(datetime(2026, 12, 20, 8, 0))
    await _call(hass, "generate")
    item = next(i for i in manager.board()["items"] if i["id"] == occ_id)
    assert (item["late"], item["assignee"]) == (0, "kim")
    # Rückgängig holt sie dann nicht mehr weg
    await _call(hass, "undo", occurrence_id=occ_id)
    assert manager.occurrences[occ_id].status == "open"

    freezer.move_to(datetime(2026, 12, 21, 8, 0))
    await _call(hass, "generate")
    assert next(i for i in manager.board()["items"] if i["id"] == occ_id)["late"] == 1


async def test_what_cannot_be_pulled(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    await _call(hass, "complete", occurrence_id=_open(entry, "beispiel_taglich").id, person="alex")

    for data, message in (
        ({"task_id": "beispiel_taglich"}, "jeden Tag"),
        ({"task_id": "beispiel_bedarf"}, "nicht an"),
        ({"task_id": "beispiel_pausiert"}, "nicht an"),
        ({"task_id": "beispiel_mittwoch", "day": "2026-12-20"}, "am 20.12. nicht an"),
        ({"task_id": "beispiel_montag", "day": "2026-12-19"}, "von morgen"),
        ({"task_id": "beispiel_montag", "day": "2026-12-27"}, "von morgen"),
        ({"task_id": "beispiel_montag", "person": "niemand"}, "Unbekannte Person"),
        ({"task_id": "gibt_es_nicht"}, "Unbekannte Aufgabe"),
    ):
        with pytest.raises(ServiceValidationError, match=message):
            await _call(hass, "pull", **data)

    # Bis eine Woche voraus, auch wenn die Karte nur zwei Tage zeigt
    response = await _call(hass, "pull", task_id="beispiel_mittwoch", person="kim")
    assert response["pulled_from"] == "2026-12-23"
    # Nicht zweimal
    with pytest.raises(ServiceValidationError, match="nicht an"):
        await _call(hass, "pull", task_id="beispiel_mittwoch", day="2026-12-23")

    # Monatlich: einmal vorgezogen und erledigt, ist sie für einen Monat weg
    occ_id = (await _call(hass, "pull", task_id="beispiel_monatlich", person="alex"))["occurrence_id"]
    await _call(hass, "complete", occurrence_id=occ_id)
    assert manager.tasks["beispiel_monatlich"].last_done == "2026-12-19"
    assert all("beispiel_monatlich" not in day for day in _preview(entry).values())
    with pytest.raises(ServiceValidationError, match="nicht an"):
        await _call(hass, "pull", task_id="beispiel_monatlich")
