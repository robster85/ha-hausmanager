"""Mehrere Wochentage, „Zeit dafür“, „nur an Tagen mit Termin“ und eigene Pflichten.

Alle Personen, Kalender und Aufgaben sind erfunden.
"""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
WORKDAYS = ["mon", "tue", "wed", "thu", "fri"]
PLAN = "calendar.beispiel_plan"


def utc(day: date, hour: int = 18) -> datetime:
    """UTC; in der Test-Zeitzone 10 Uhr am selben Tag."""
    return datetime(day.year, day.month, day.day, hour, 0)


SATURDAY = date(2026, 12, 19)
MONDAY = date(2026, 12, 21)


class FakeCalendar(CalendarEntity):
    """Kalender mit festen Terminen."""

    _attr_should_poll = False

    def __init__(self, entity_id: str, events: list[CalendarEvent]) -> None:
        self.entity_id = entity_id
        self._attr_name = "Beispielplan"
        self.events = events

    @property
    def event(self) -> CalendarEvent | None:
        return None

    async def async_get_events(self, hass: HomeAssistant, start: datetime, end: datetime) -> list[CalendarEvent]:
        return [e for e in self.events if e.start_datetime_local < end and e.end_datetime_local > start]


def morning(day: date) -> CalendarEvent:
    tz = dt_util.get_default_time_zone()
    return CalendarEvent(
        start=datetime.combine(day, datetime.min.time().replace(hour=8), tz),
        end=datetime.combine(day, datetime.min.time().replace(hour=13), tz),
        summary="Beispiel",
    )


async def _calendar(hass: HomeAssistant, events: list[CalendarEvent]) -> None:
    assert await async_setup_component(hass, "calendar", {})
    await hass.data[DATA_COMPONENT].async_add_entities([FakeCalendar(PLAN, events)])
    await hass.async_block_till_done()


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, persons: list[dict[str, Any]], tasks: list[dict[str, Any]]
) -> MockConfigEntry:
    freezer.move_to(utc(SATURDAY))
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "import_data", {"persons": persons, "tasks": tasks}, blocking=True, return_response=True
    )
    await _settle(hass, freezer)
    await _generate(hass)
    return entry


async def _generate(hass: HomeAssistant) -> int:
    return (await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True))["created"]


async def _go_to(hass: HomeAssistant, freezer: FrozenDateTimeFactory, day: date) -> int:
    freezer.move_to(utc(day))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    return await _generate(hass)


async def _complete_all(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    for occ in [o for o in entry.runtime_data.occurrences.values() if o.status == "open"]:
        await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)


def _due(entry: MockConfigEntry, task_id: str) -> list[str]:
    return sorted(o.due for o in entry.runtime_data.occurrences.values() if o.task_id == task_id)


async def test_several_weekdays_and_only_on_days_with_an_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    # Termine nur Montag und Dienstag, danach Urlaub bis in den Januar
    await _calendar(hass, [morning(MONDAY), morning(MONDAY + timedelta(days=1)), morning(date(2027, 1, 7))])
    tasks = [
        {"name": "Beispiel werktags", "rhythm": "weekly", "duration": 5, "weekdays": WORKDAYS, "day_calendar": PLAN},
        # Fehlt der Kalender, gilt jeder Tag
        {
            "name": "Beispiel ohne Kalender",
            "rhythm": "weekly",
            "duration": 5,
            "weekdays": WORKDAYS,
            "day_calendar": "calendar.gibt_es_nicht",
        },
        {"name": "Beispiel alt", "rhythm": "weekly", "duration": 5, "weekday": "wed"},
    ]
    entry = await _setup(hass, freezer, [{"name": "Alex"}], tasks)
    manager = entry.runtime_data
    assert manager.tasks["beispiel_werktags"].weekdays == [0, 1, 2, 3, 4]
    assert manager.tasks["beispiel_alt"].weekdays == [2]

    # Samstag ist kein Werktag; Vorschau auf Montag zeigt beide
    assert _due(entry, "beispiel_werktags") == _due(entry, "beispiel_ohne_kalender") == []
    assert {t.id for t, _ in manager.upcoming(MONDAY)} == {"beispiel_werktags", "beispiel_ohne_kalender"}

    # Die Pflege-Ansicht bekommt nur die Tage mit Termin, nie die Termine
    catalog = manager.catalog()
    assert catalog["calendars"] == [
        {"id": PLAN, "name": "Beispielplan", "days": ["2026-12-21", "2026-12-22"]},
        {"id": "calendar.gibt_es_nicht", "name": "calendar.gibt_es_nicht", "days": None},
    ]
    assert catalog["calendar_range"] == ["2026-12-14", "2027-01-02"]
    assert "Beispiel'" not in str(catalog["calendars"]) and "08:00" not in str(catalog)

    for offset in range(5):
        await _go_to(hass, freezer, MONDAY + timedelta(days=offset))
        await _complete_all(hass, entry)
    assert _due(entry, "beispiel_werktags") == ["2026-12-21", "2026-12-22"]
    assert _due(entry, "beispiel_ohne_kalender") == [f"2026-12-2{d}" for d in range(1, 6)]
    assert _due(entry, "beispiel_alt") == ["2026-12-23"]

    # Nach dem Urlaub wieder, sobald der Kalender Termine hat
    for offset in range(4, 8):
        await _go_to(hass, freezer, date(2027, 1, offset))
        await _complete_all(hass, entry)
    assert _due(entry, "beispiel_werktags")[-1] == "2027-01-07"
    assert "2027-01-05" not in _due(entry, "beispiel_werktags")
    assert manager.catalog()["calendar_range"] == ["2027-01-04", "2027-01-21"]


async def test_time_for_it(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    tasks = [
        {"name": "Beispiel Woche", "rhythm": "weekly", "duration": 15, "weekdays": ["mon"], "deadline_days": 6},
        {"name": "Beispiel sofort", "rhythm": "weekly", "duration": 5, "weekdays": ["mon"]},
    ]
    entry = await _setup(hass, freezer, [{"name": "Alex"}], tasks)
    manager = entry.runtime_data

    def items() -> dict[str, tuple[str | None, int]]:
        return {i["task_id"]: (i["until"], i["late"]) for i in manager.board()["items"] if i["status"] == "open"}

    await _go_to(hass, freezer, MONDAY)
    assert items() == {"beispiel_woche": ("2026-12-27", 0), "beispiel_sofort": (None, 0)}
    await _go_to(hass, freezer, date(2026, 12, 27))
    assert items() == {"beispiel_woche": ("2026-12-27", 0), "beispiel_sofort": (None, 6)}
    # Am nächsten Montag ist der Termin überfällig; solange er offen ist, kommt kein zweiter
    await _go_to(hass, freezer, date(2026, 12, 28))
    assert items()["beispiel_woche"] == ("2026-12-27", 1)


async def test_own_duties_count_only_for_their_person(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _calendar(hass, [morning(MONDAY), morning(MONDAY + timedelta(days=1))])
    persons = [{"name": "Alex", "share": 100}, {"name": "Kim", "child": True, "share": 50}]
    tasks = [
        {"name": "Beispiel gemeinsam", "rhythm": "daily", "duration": 10},  # 2 P am Tag
        {
            "name": "Beispiel eigen",
            "rhythm": "weekly",
            "duration": 25,
            "weekdays": WORKDAYS,  # 5 P am Tag
            "default_assignee": "kim",
            "own_duty": True,
            "day_calendar": PLAN,
        },
    ]
    entry = await _setup(hass, freezer, persons, tasks)
    manager = entry.runtime_data
    assert manager.board()["own_duties"] is True

    # Woche mit zwei Tagen im Kalender: gemeinsam 14 P nach Anteil, dazu 10 P nur für Kim
    total, targets = manager._week_plan(MONDAY)
    assert total == 14
    assert (targets["alex"].full, targets["kim"].full) == (9, 5 + 10)
    # Urlaubswoche: keine eigenen Pflichten
    _, targets = manager._week_plan(date(2026, 12, 28))
    assert (targets["alex"].full, targets["kim"].full) == (9, 5)

    # Ohne „eigene Pflicht“ zählt dieselbe Aufgabe zur gemeinsamen Arbeit
    await hass.services.async_call(
        DOMAIN, "set_task", {"task_id": "beispiel_eigen", "own_duty": False}, blocking=True, return_response=True
    )
    total, targets = manager._week_plan(MONDAY)
    assert (total, targets["alex"].full, targets["kim"].full) == (24, 16, 8)
    await hass.services.async_call(
        DOMAIN, "set_task", {"task_id": "beispiel_eigen", "own_duty": True}, blocking=True, return_response=True
    )

    # Erledigte eigene Pflichten bringen Kim Punkte, zählen aber nicht für die Verteilung der Hausarbeit
    await _go_to(hass, freezer, MONDAY)
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_eigen")
    assert occ.assignee == "kim"
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id}, blocking=True)
    assert manager.week_points("kim", MONDAY) == 5
    assert manager._week_loads(MONDAY)["kim"] == 0
    assert manager.score("kim").full == 15


async def test_own_duty_needs_a_fixed_person(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [{"name": "Alex"}], [])
    task = {"name": "Beispiel eigen", "rhythm": "daily", "duration": 5, "own_duty": True}
    with pytest.raises(ServiceValidationError, match="fest zuständige Person"):
        await hass.services.async_call(DOMAIN, "set_task", task, blocking=True, return_response=True)
    assert "beispiel_eigen" not in entry.runtime_data.tasks
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "set_task", {**task, "own_duty": False, "deadline_days": 61}, blocking=True, return_response=True
        )


async def test_own_duty_added_mid_week_counts_from_that_day(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    persons = [{"name": "Alex", "share": 100}, {"name": "Kim", "child": True, "share": 50}]
    entry = await _setup(hass, freezer, persons, [{"name": "Beispiel gemeinsam", "rhythm": "daily", "duration": 10}])
    manager = entry.runtime_data
    await _go_to(hass, freezer, MONDAY)
    assert manager.plan["week"] == "2026-12-21"
    assert manager.score("kim").full == 5

    # Mittwoch kommt eine eigene Pflicht dazu: es zählen Mittwoch bis Freitag, nicht Montag und Dienstag
    wednesday = MONDAY + timedelta(days=2)
    freezer.move_to(utc(wednesday))
    task = {"name": "Beispiel eigen", "rhythm": "weekly", "duration": 25, "weekdays": WORKDAYS}
    await hass.services.async_call(
        DOMAIN,
        "set_task",
        {**task, "default_assignee": "kim", "own_duty": True},
        blocking=True,
        return_response=True,
    )
    assert manager.score("kim").full == 5 + 15
    assert await _generate(hass) == 1
    assert manager.score("kim").full == 5 + 15
    # Der gemeinsame Teil bleibt fest
    assert (manager.plan["total"], manager.score("alex").full) == (14, 9)

    # Übersprungenes zählt nicht
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_eigen")
    await hass.services.async_call(DOMAIN, "skip", {"occurrence_id": occ.id}, blocking=True)
    assert manager.score("kim").full == 5 + 10
