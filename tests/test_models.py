"""Tests der reinen Logik, ohne Home Assistant.

models.py wird per Dateipfad geladen, damit das Paket (das Home Assistant
importiert) nicht mitgeladen wird. Alle Daten sind erfunden.
"""

import importlib.util
import sys
from datetime import date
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
