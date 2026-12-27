"""Automatische und manuelle Zuteilung. Alle Personen, Kalender und Aufgaben sind erfunden."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr
AUTO = {"auto_assign": True}


class FakeCalendar(CalendarEntity):
    """Kalender mit festen Terminen."""

    _attr_should_poll = False

    def __init__(self, entity_id: str, events: list[CalendarEvent]) -> None:
        self.entity_id = entity_id
        self._attr_name = entity_id.split(".")[1]
        self.events = events

    @property
    def event(self) -> CalendarEvent | None:
        return None

    async def async_get_events(self, hass: HomeAssistant, start: datetime, end: datetime) -> list[CalendarEvent]:
        return [e for e in self.events if e.start_datetime_local < end and e.end_datetime_local > start]


def local(hour: int, minute: int = 0, day: int = 19) -> datetime:
    """Zeitpunkt in der Zeitzone von Home Assistant."""
    return datetime(2026, 12, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def appointment(start: datetime, end: datetime, summary: str = "Termin") -> CalendarEvent:
    return CalendarEvent(start=start, end=end, summary=summary)


def all_day(day: date, summary: str) -> CalendarEvent:
    return CalendarEvent(start=day, end=day + timedelta(days=1), summary=summary)


def daily(name: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "rhythm": "daily", "duration": 10, **extra}


async def _calendars(hass: HomeAssistant, calendars: dict[str, list[CalendarEvent]]) -> None:
    assert await async_setup_component(hass, "calendar", {})
    await hass.data[DATA_COMPONENT].async_add_entities([FakeCalendar(e, events) for e, events in calendars.items()])
    await hass.async_block_till_done()


async def _setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    persons: list[dict[str, Any]],
    tasks: list[dict[str, Any]],
    options: dict[str, Any] | None = None,
) -> MockConfigEntry:
    """Einrichten, Personen und Aufgaben anlegen und die heutigen Termine erzeugen."""
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "import_data", {"persons": persons, "tasks": tasks}, blocking=True, return_response=True
    )
    await _settle(hass, freezer)
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    return entry


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Die verzögerte Neuladung nach Änderungen an Personen/Knöpfen abwarten."""
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _assignees(entry: MockConfigEntry) -> dict[str, str | None]:
    """Aufgabe → Person der offenen Termine."""
    manager = entry.runtime_data
    return {o.task_id: o.assignee for o in manager.occurrences.values() if o.status == "open"}


def _occurrence(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


async def _auto_assign(hass: HomeAssistant) -> int:
    result = await hass.services.async_call(DOMAIN, "auto_assign", {}, blocking=True, return_response=True)
    return result["assigned"]


async def test_off_by_default_and_switched_in_settings(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(
        hass, freezer, [{"name": "Alex"}, {"name": "Kim"}], [daily("Beispiel eins"), daily("Beispiel zwei")]
    )
    assert entry.runtime_data.auto_assign is False
    assert _assignees(entry) == {"beispiel_eins": None, "beispiel_zwei": None}

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "settings"
    table = "6:20, 8:25, 10:30, 12:40, 14:50, 16:60"
    assert result["data_schema"]({}) == {"auto_assign": False, "age_shares": table}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"auto_assign": True, "age_shares": table}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    # Einschalten verteilt sofort, was offen ist
    assert entry.options == {
        **AUTO,
        "age_shares": table,
        "household_entity": None,
        "household_state": None,
        "maintain_users": [],
    }
    assert sorted(_assignees(entry).values()) == ["alex", "kim"]
    assert hass.states.get("todo.hausmanager_familie").state == "0"

    # Haushalt aussetzen: Entität und Zustand nur zusammen
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"auto_assign": True, "age_shares": table, "household_entity": "input_select.beispiel"}
    )
    assert result["errors"] == {"household_state": "household"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "auto_assign": True,
            "age_shares": table,
            "household_entity": "input_select.beispiel",
            "household_state": "Weg",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.household_rule() == ("input_select.beispiel", "Weg")

    # Ausschalten nimmt nichts zurück, Neues bleibt aber auf der Familienliste
    hass.config_entries.async_update_entry(entry, options={"auto_assign": False})
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "set_task", {"name": "Beispiel drei", "rhythm": "daily", "duration": 5}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert _assignees(entry)["beispiel_drei"] is None
    assert sorted(a for a in _assignees(entry).values() if a) == ["alex", "kim"]


async def test_shares_decide_who_gets_how_much(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    tasks = [daily(f"Beispiel {n}") for n in range(6)]
    entry = await _setup(
        hass, freezer, [{"name": "Alex"}, {"name": "Kim", "share": 50}, {"name": "Sam", "share": 0}], tasks, AUTO
    )
    assignees = list(_assignees(entry).values())
    assert assignees.count("alex") == 4
    assert assignees.count("kim") == 2
    assert "sam" not in assignees
    assert await _auto_assign(hass) == 0


async def test_done_work_counts_for_the_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    tasks = [
        {"name": "Beispiel lang", "rhythm": "on_demand", "duration": 60},
        {"name": "Beispiel kurz", "rhythm": "on_demand", "duration": 10},
    ]
    entry = await _setup(hass, freezer, [{"name": "Alex"}, {"name": "Kim"}], tasks, AUTO)

    await hass.services.async_call("button", "press", {"entity_id": "button.hausmanager_beispiel_lang"}, blocking=True)
    await hass.async_block_till_done()
    long_one = _occurrence(entry, "beispiel_lang")
    assert long_one.assignee == "alex"
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": long_one.id}, blocking=True)

    # Alex hat diese Woche schon 60 Minuten erledigt, also ist Kim dran
    await hass.services.async_call("button", "press", {"entity_id": "button.hausmanager_beispiel_kurz"}, blocking=True)
    await hass.async_block_till_done()
    assert _occurrence(entry, "beispiel_kurz").assignee == "kim"


async def test_manual_assignment_is_kept(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(
        hass, freezer, [{"name": "Alex"}, {"name": "Kim"}], [daily("Beispiel eins"), daily("Beispiel zwei")]
    )
    first, second = _occurrence(entry, "beispiel_eins"), _occurrence(entry, "beispiel_zwei")
    # Ausdrücklich auf die Familienliste und ausdrücklich zu Kim
    await hass.services.async_call(DOMAIN, "assign", {"occurrence_id": first.id}, blocking=True)
    await hass.services.async_call(DOMAIN, "assign", {"occurrence_id": second.id, "person": "kim"}, blocking=True)
    assert first.manual and second.manual

    hass.config_entries.async_update_entry(entry, options=AUTO)
    await hass.async_block_till_done()
    assert await _auto_assign(hass) == 0
    assert _assignees(entry) == {"beispiel_eins": None, "beispiel_zwei": "kim"}

    # Auch der nächtliche Lauf lässt beides in Ruhe
    freezer.move_to(dt_util.as_utc(local(0, 0, day=20) + timedelta(seconds=5)))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _assignees(entry) == {"beispiel_eins": None, "beispiel_zwei": "kim"}

    # Wird Kim entfernt, ist ihr Termin wieder frei für die Automatik
    await hass.services.async_call(DOMAIN, "remove_person", {"person_id": "kim"}, blocking=True)
    assert second.assignee is None and not second.manual
    assert await _auto_assign(hass) == 1
    assert _assignees(entry) == {"beispiel_eins": None, "beispiel_zwei": "alex"}
    await _settle(hass, freezer)


async def test_fixed_assignee_stays(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _calendars(hass, {"calendar.kim_beispiel": [appointment(local(14), local(18))]})
    tasks = [
        daily("Beispiel fest", time_of_day="afternoon", default_assignee="kim"),
        daily("Beispiel nur Kim", time_of_day="afternoon", eligible=["kim"]),
    ]
    entry = await _setup(
        hass, freezer, [{"name": "Alex"}, {"name": "Kim", "calendars": ["calendar.kim_beispiel"]}], tasks, AUTO
    )
    assert _assignees(entry) == {"beispiel_fest": "kim", "beispiel_nur_kim": "kim"}


async def test_appointments_block_the_time_of_day(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _calendars(
        hass,
        {
            "calendar.alex_beispiel": [
                appointment(local(14, 30), local(15)),
                all_day(date(2026, 12, 19), "Ganztägig"),  # zählt nicht
            ],
            "calendar.kim_beispiel": [appointment(local(13), local(13, 40))],
        },
    )
    persons = [
        {"name": "Alex", "calendars": ["calendar.alex_beispiel"]},
        {"name": "Kim", "calendars": ["calendar.kim_beispiel"]},
    ]
    tasks = [
        daily("Beispiel Nachmittag", time_of_day="afternoon", duration=30),
        daily("Beispiel Abend", time_of_day="evening", duration=20),
    ]
    entry = await _setup(hass, freezer, persons, tasks, AUTO)
    # Alex hat am Nachmittag einen Termin, abends sind beide frei und Kim hat weniger
    assert _assignees(entry) == {"beispiel_nachmittag": "kim", "beispiel_abend": "alex"}


async def test_buffer_and_nobody_free(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _calendars(
        hass,
        {
            "calendar.alex_beispiel": [appointment(local(14, 30), local(15))],
            "calendar.kim_beispiel": [appointment(local(13), local(13, 40))],
        },
    )
    persons = [
        {"name": "Alex", "calendars": ["calendar.alex_beispiel"]},
        # Mit 30 Minuten Weg ist Kim bis 14:10 unterwegs
        {"name": "Kim", "calendars": ["calendar.kim_beispiel"], "buffer": 30},
    ]
    tasks = [daily("Beispiel Nachmittag", time_of_day="afternoon"), daily("Beispiel jederzeit")]
    entry = await _setup(hass, freezer, persons, tasks, AUTO)
    # Niemand hat Zeit: bleibt auf der Familienliste. Ohne Tageszeit zählt der Kalender nicht.
    assert _assignees(entry) == {"beispiel_nachmittag": None, "beispiel_jederzeit": "alex"}


@pytest.mark.parametrize(("title", "alex_count"), [("Ruhetag", 1), ("ruhetag am Wochenende", 1), ("Arbeitstag", 2)])
async def test_special_days_change_the_share(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, title: str, alex_count: int
) -> None:
    await _calendars(
        hass,
        {
            "calendar.alex_tage": [
                all_day(date(2026, 12, 19), title),
                all_day(date(2026, 12, 18), "Ruhetag"),  # gestern, zählt heute nicht
            ]
        },
    )
    persons = [
        {"name": "Alex", "load_calendar": "calendar.alex_tage", "load_keywords": ["Ruhetag"], "load_share": 50},
        {"name": "Kim"},
    ]
    tasks = [daily(f"Beispiel {n}") for n in range(3)]
    entry = await _setup(hass, freezer, persons, tasks, AUTO)
    assignees = list(_assignees(entry).values())
    assert assignees.count("alex") == alex_count
    assert assignees.count("kim") == 3 - alex_count


async def test_special_days_lower_the_weekly_goal(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await _calendars(
        hass,
        {"calendar.alex_tage": [all_day(date(2026, 12, 19), "Ruhetag"), all_day(date(2026, 12, 20), "Ruhetag")]},
    )
    persons = [
        {"name": "Alex", "load_calendar": "calendar.alex_tage", "load_keywords": ["Ruhetag"], "load_share": 50},
        {"name": "Kim"},
    ]
    tasks = [daily(f"Beispiel {n}", duration=15) for n in range(3)]  # 3 × 3 P an 2 Tagen = 18 P
    entry = await _setup(hass, freezer, persons, tasks)
    # Alex hat an beiden Tagen den halben Anteil: voller Anteil 18 × 50 / 150 = 6 P, Kim 12 P
    assert entry.runtime_data.plan["targets"] == {"alex": [6, 5, 3], "kim": [12, 11, 6]}
    # Der Grund steht nirgends, nur das Ziel
    attributes = hass.states.get("sensor.hausmanager_alex_punkte").attributes
    assert attributes["week_goal"] == 5
    assert not {"share", "load_share", "load_calendar", "load_keywords", "calendars"} & set(attributes)


async def test_trigger_picks_someone_free_soon(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    # Jetzt ist es 10 Uhr, Alex hat gleich einen Termin
    await _calendars(hass, {"calendar.alex_beispiel": [appointment(local(10, 30), local(11, 30))]})
    persons = [{"name": "Alex", "calendars": ["calendar.alex_beispiel"]}, {"name": "Kim"}]
    tasks = [{"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5}]
    entry = await _setup(hass, freezer, persons, tasks, AUTO)

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.hausmanager_beispiel_bedarf"}, blocking=True
    )
    await hass.async_block_till_done()
    occ = _occurrence(entry, "beispiel_bedarf")
    assert (occ.assignee, occ.manual) == ("kim", False)

    # Mit Person ausgelöst gilt als von Hand zugeteilt
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id}, blocking=True)
    result = await hass.services.async_call(
        DOMAIN, "trigger", {"task_id": "beispiel_bedarf", "person": "alex"}, blocking=True, return_response=True
    )
    occ = entry.runtime_data.occurrences[result["occurrence_id"]]
    assert (occ.assignee, occ.manual) == ("alex", True)


async def test_missing_calendars_mean_free(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    persons = [{"name": "Alex", "calendars": ["calendar.gibt_es_nicht"]}, {"name": "Kim"}]
    tasks = [daily("Beispiel Nachmittag", time_of_day="afternoon")]
    entry = await _setup(hass, freezer, persons, tasks, AUTO)
    assert _assignees(entry) == {"beispiel_nachmittag": "alex"}

    # Auch wenn es Kalender gibt, nur diesen nicht
    await _calendars(hass, {"calendar.kim_beispiel": []})
    await hass.services.async_call(
        DOMAIN, "set_task", {"name": "Beispiel Abend", "rhythm": "daily", "duration": 5}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert _assignees(entry)["beispiel_abend"] == "kim"


async def test_generate_waits_until_started(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    freezer.move_to(SATURDAY)
    hass_storage["hausmanager.data"] = {
        "version": 1,
        "minor_version": 1,
        "key": "hausmanager.data",
        "data": {
            "persons": [{"id": "alex", "name": "Alex"}],
            "tasks": [{"id": "beispiel", "name": "Beispiel", "rhythm": "daily", "duration": 10}],
            "occurrences": [],
        },
    }
    hass.set_state(CoreState.not_running)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options=AUTO)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.occurrences == {}

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert _assignees(entry) == {"beispiel": "alex"}


async def test_person_fields_in_form_and_action(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer, [], [])

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "person_add"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Kim",
            "child": True,
            "color": [0, 0, 0],
            "share": 40,
            "calendars": ["calendar.kim_beispiel"],
            "buffer": 30,
            "load_calendar": "calendar.kim_tage",
            "load_keywords": [" Ruhetag ", " "],
            "load_share": 50,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    kim = entry.runtime_data.persons["kim"]
    assert (kim.share, kim.calendars, kim.buffer, kim.load_calendar, kim.load_keywords, kim.load_share) == (
        40,
        ["calendar.kim_beispiel"],
        30,
        "calendar.kim_tage",
        ["Ruhetag"],
        50,
    )
    await _settle(hass, freezer)

    # Beim Bearbeiten steht drin, was gespeichert ist
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "person_edit"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"person_id": "kim"})
    defaults = result["data_schema"]({"name": "Kim"})
    assert (defaults["share"], defaults["buffer"], defaults["load_share"]) == (40, 30, 50)
    suggested = {str(key): key.description for key in result["data_schema"].schema if key.description}
    assert suggested["calendars"] == {"suggested_value": ["calendar.kim_beispiel"]}
    assert suggested["load_keywords"] == {"suggested_value": ["Ruhetag"]}

    # Die Aktion prüft die Werte
    for bad in ({"share": 120}, {"buffer": 500}, {"calendars": ["light.lampe"]}, {"load_calendar": "sensor.x"}):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(
                DOMAIN, "set_person", {"person_id": "kim", **bad}, blocking=True, return_response=True
            )
    result = await hass.services.async_call(
        DOMAIN, "set_person", {"person_id": "kim", "share": 20, "calendars": []}, blocking=True, return_response=True
    )
    assert result == {"person_id": "kim", "created": False}
    kim = entry.runtime_data.persons["kim"]
    assert (kim.share, kim.calendars) == (20, [])
