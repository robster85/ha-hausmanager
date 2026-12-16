"""Tests der reinen Logik, ohne Home Assistant.

models.py wird per Dateipfad geladen, damit das Paket (das Home Assistant
importiert) nicht mitgeladen wird. Alle Daten sind erfunden.
"""

import importlib.util
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

_PATH = Path(__file__).parents[1] / "custom_components" / "hausmanager" / "models.py"
_spec = importlib.util.spec_from_file_location("hausmanager_models", _PATH)
m = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = m
_spec.loader.exec_module(m)


def task(**kw):
    base = {"id": "t", "name": "Beispiel", "rhythm": m.WEEKLY, "duration": 10}
    return m.Task(**{**base, **kw})


@pytest.mark.parametrize(("minutes", "points"), [(1, 1), (5, 1), (6, 2), (10, 2), (15, 3), (60, 12), (0, 1)])
def test_points_per_started_five_minutes(minutes, points):
    assert m.points_for(minutes) == points


def test_milestones():
    assert m.milestones(8, 10) == {"fireworks": True, "gems": 0}
    assert m.milestones(10, 12) == {"fireworks": False, "gems": 0}
    assert m.milestones(48, 52) == {"fireworks": True, "gems": 1}
    assert m.milestones(45, 105) == {"fireworks": True, "gems": 2}
    assert m.milestones(20, 15) == {"fireworks": False, "gems": 0}


def test_level_and_gems():
    assert m.level_for(0) == 1
    assert m.level_for(99) == 1
    assert m.level_for(100) == 2
    assert m.gem_name(0) == m.GEMS[0]
    assert m.gem_name(len(m.GEMS)) == m.GEMS[0]


def test_daily_on_demand_inactive():
    day = date(2026, 12, 16)
    assert m.is_due(task(rhythm=m.DAILY), day)
    assert not m.is_due(task(rhythm=m.ON_DEMAND), day)
    assert not m.is_due(task(rhythm=m.DAILY, active=False), day)


def test_weekly_on_weekday_default_monday():
    saturday, monday = date(2026, 12, 19), date(2026, 12, 21)
    assert m.is_due(task(weekday=5), saturday)
    assert not m.is_due(task(weekday=4), saturday)
    assert m.is_due(task(), monday)


def test_biweekly_parity():
    # 18.12.2026: Freitag in KW 51 (ungerade), 25.12.2026: Freitag in KW 52 (gerade)
    fri_odd, fri_even = date(2026, 12, 18), date(2026, 12, 25)
    even = task(rhythm=m.BIWEEKLY, weekday=4, week_parity="even")
    odd = task(rhythm=m.BIWEEKLY, weekday=4, week_parity="odd")
    assert m.is_due(even, fri_even) and not m.is_due(even, fri_odd)
    assert m.is_due(odd, fri_odd) and not m.is_due(odd, fri_even)


def test_monthly_and_longer_from_last_done():
    t = task(rhythm=m.MONTHLY, last_done="2026-11-20")
    assert not m.is_due(t, date(2026, 12, 19))
    assert m.is_due(t, date(2026, 12, 20))
    assert m.is_due(task(rhythm=m.QUARTERLY), date(2026, 12, 20))  # nie erledigt → fällig
    assert not m.is_due(task(rhythm=m.YEARLY, last_done="2026-03-01"), date(2026, 12, 20))
    # mit Wochentag nur an diesem Tag
    assert not m.is_due(task(rhythm=m.MONTHLY, weekday=0), date(2026, 12, 20))


def test_add_months_caps_month_end():
    assert m.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert m.add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)
    assert m.add_months(date(2027, 12, 15), 6) == date(2028, 6, 15)


def test_postpone_limit():
    t = task(max_postpone_days=3)
    occ = m.Occurrence(task_id="t", due="2026-12-16")
    assert m.can_postpone(t, occ, 3)
    occ.postponed = 2
    assert m.can_postpone(t, occ, 1)
    assert not m.can_postpone(t, occ, 2)
    assert not m.can_postpone(task(max_postpone_days=0), m.Occurrence(task_id="t", due="x"), 1)


@pytest.mark.parametrize(
    "bad",
    [
        {"name": " "},
        {"rhythm": "sometimes"},
        {"duration": 0},
        {"duration": 2.5},
        {"weekday": 7},
        {"week_parity": "both"},
        {"time_of_day": "night"},
        {"max_postpone_days": -1},
    ],
)
def test_check_task_rejects(bad):
    with pytest.raises(ValueError):
        m.check_task(task(**bad))


def test_check_task_and_person_accept_valid():
    m.check_task(task(rhythm=m.BIWEEKLY, weekday=4, week_parity="odd", time_of_day="evening"))
    m.check_person(m.Person(id="alex", name="Alex", color="#a1b2c3"))
    with pytest.raises(ValueError):
        m.check_person(m.Person(id="alex", name="Alex", color="blau"))


def test_weekday_index():
    assert m.weekday_index("mon") == 0
    assert m.weekday_index("SUN") == 6
    assert m.weekday_index(3) == 3
    assert m.weekday_index(None) is None
    with pytest.raises(ValueError):
        m.weekday_index("someday")
    with pytest.raises(ValueError):
        m.weekday_index(9)


def test_roundtrip_ignores_unknown_keys():
    data = task().as_dict() | {"legacy": 1}
    assert m.Task.from_dict(data) == task()


# ------------------------------------------------------------------ Zuteilung

TZ = timezone(timedelta(hours=1))
DAY = date(2026, 12, 16)


def at(hour, minute=0):
    return datetime(2026, 12, 16, hour, minute, tzinfo=TZ)


def test_window_for_time_of_day():
    assert m.window_for(DAY, "morning", TZ) == (at(6, 30), at(9))
    assert m.window_for(DAY, "afternoon", TZ) == (at(14), at(18))
    assert m.window_for(DAY, "evening", TZ) == (at(18), at(21))
    assert m.window_for(DAY, None, TZ) is None


def test_is_busy_with_buffer():
    afternoon = (at(14), at(18))
    lunch = [(at(13), at(13, 40))]
    assert not m.is_busy(lunch, *afternoon)
    assert not m.is_busy(lunch, *afternoon, buffer_minutes=20)
    assert m.is_busy(lunch, *afternoon, buffer_minutes=30)
    assert m.is_busy([(at(15), at(15, 30))], *afternoon)
    # Ein Termin, der genau am Fensterbeginn endet, stört nicht
    assert not m.is_busy([(at(13), at(14))], *afternoon)
    assert not m.is_busy([], *afternoon, buffer_minutes=240)


def test_matches_keyword_ignores_case():
    assert m.matches_keyword("Großer Ruhetag", ["ruhetag"])
    assert m.matches_keyword("RUHETAG", [" Ruhetag "])
    assert not m.matches_keyword("Arbeitstag", ["Ruhetag"])
    assert not m.matches_keyword(None, ["Ruhetag"])
    assert not m.matches_keyword("Ruhetag", [])
    assert not m.matches_keyword("Ruhetag", ["  "])


def test_pick_assignee_follows_share():
    loads = {"alex": 0.0, "kim": 0.0}
    shares = {"alex": 100.0, "kim": 50.0}
    picked = []
    for _ in range(6):
        person = m.pick_assignee(["alex", "kim"], loads, shares, 10)
        loads[person] += 10
        picked.append(person)
    assert picked.count("alex") == 4 and picked.count("kim") == 2


def test_pick_assignee_ties_and_exclusions():
    # Gleichstand: zuerst die geringere Last, dann die Reihenfolge
    assert m.pick_assignee(["alex", "kim"], {"alex": 10, "kim": 10}, {"alex": 100, "kim": 100}, 5) == "alex"
    assert m.pick_assignee(["alex", "kim"], {"alex": 0, "kim": 0}, {"alex": 100, "kim": 100}, 5) == "alex"
    # Anteil 0 heißt nie, ohne Kandidaten bleibt es offen
    assert m.pick_assignee(["alex", "kim"], {}, {"alex": 0, "kim": 100}, 5) == "kim"
    assert m.pick_assignee(["alex"], {}, {"alex": 0}, 5) is None
    assert m.pick_assignee([], {}, {}, 5) is None


@pytest.mark.parametrize(
    "bad",
    [
        {"share": 120},
        {"share": -5},
        {"share": True},
        {"load_share": 101},
        {"buffer": 241},
        {"buffer": 2.5},
        {"calendars": ["light.lampe"]},
        {"load_calendar": "sensor.irgendwas"},
        {"load_keywords": ["  "]},
    ],
)
def test_check_person_rejects(bad):
    with pytest.raises(ValueError):
        m.check_person(m.Person(id="alex", name="Alex", **bad))


def test_person_defaults_and_old_data():
    # Gespeicherte Daten von 0.1 kennen die neuen Felder nicht
    person = m.Person.from_dict({"id": "alex", "name": "Alex", "points": 12})
    assert (person.share, person.calendars, person.buffer, person.load_share) == (100, [], 0, 100)
    assert m.Occurrence.from_dict({"task_id": "t", "due": "2026-12-16"}).manual is False
    m.check_person(
        m.Person(
            id="kim",
            name="Kim",
            share=40,
            calendars=["calendar.kim"],
            buffer=40,
            load_calendar="calendar.kim",
            load_keywords=["Ruhetag"],
            load_share=50,
        )
    )
