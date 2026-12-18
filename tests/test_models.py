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


def test_round_half_up():
    assert [m.round_half_up(x) for x in (0.4, 0.5, 2.5, 3.5, 5.49)] == [0, 1, 3, 4, 5]


def test_level_needs_one_star_more_each_time():
    # Level 2 bei 2 Sternen, 3 bei 5, 4 bei 9, 5 bei 14 …
    assert [m.level_for(s) for s in (0, 1, 2, 4, 5, 8, 9, 13, 14, 53, 54)] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 9, 10]


def test_gems_every_six_stars():
    assert [m.gems_for(s) for s in (0, 5, 6, 23, 24, 35, 36, 60, -3)] == [0, 0, 1, 3, 4, 5, 6, 6, 0]
    assert m.gem_name(0) is None
    assert m.gem_name(1) == "Rubin"
    assert m.gem_name(4) == "Amethyst"  # nach einer Saison im Standard
    assert m.gem_name(6) == m.gem_name(9) == "Diamant"


def test_targets_follow_the_share():
    # Erfundene Wochenarbeit von 141 Punkten, Anteile 100/100/40/20
    assert m.targets_for(141, 100, 260) == m.Targets(full=54, goal=49, cap=25)
    assert m.targets_for(141, 40, 260) == m.Targets(full=22, goal=20, cap=10)
    assert m.targets_for(141, 20, 260) == m.Targets(full=11, goal=10, cap=5)
    assert m.targets_for(2, 100, 100) == m.Targets(full=2, goal=2, cap=1)
    for args in ((0, 100, 100), (141, 0, 260), (141, 100, 0), (1, 20, 260)):
        assert m.targets_for(*args) == m.NO_TARGETS


def test_score_week_goal_bonus_and_pot():
    t = m.Targets(full=54, goal=49, cap=25)
    below = m.score_week(40, t, 10)
    assert (below.reached, below.extra, below.bonus, below.pot, below.stars) == (False, 0, 0, 10, 0)
    # Ziel erreicht, aber nicht über dem vollen Anteil: kein Bonus
    at_goal = m.score_week(54, t, 0)
    assert (at_goal.reached, at_goal.extra, at_goal.capped, at_goal.stars) == (True, 0, False, 1)
    more = m.score_week(60, t, 10)
    assert (more.extra, more.pot, more.bonus, more.stars) == (6, 16, 0, 1)
    # Bonus höchstens bis zur Grenze; ein ganzes Wochenziel im Topf gibt einen Bonusstern, der Rest bleibt
    lots = m.score_week(80, t, 48)
    assert (lots.extra, lots.capped, lots.bonus, lots.pot, lots.stars) == (25, True, 1, 24, 2)
    assert m.score_week(5, m.NO_TARGETS, 7) == m.WeekScore(5, 0, 0, 0, False, 0, False, 0, 7, 0)
    assert m.score_week(10, t, -4).pot == 0


def test_start_date():
    daily = task(rhythm=m.DAILY, start="2026-12-21")
    assert not m.is_due(daily, date(2026, 12, 20))
    assert m.is_due(daily, date(2026, 12, 21))
    # Monatlich ohne letzte Erledigung: ab dem Startdatum fällig (am Wochentag, wenn einer gesetzt ist)
    monthly = task(rhythm=m.MONTHLY, start="2027-01-09", weekdays=[5])
    assert not m.is_due(monthly, date(2027, 1, 2))
    assert m.is_due(monthly, date(2027, 1, 9))
    assert m.is_due(task(rhythm=m.MONTHLY, start="2026-01-01", last_done="2026-12-01"), date(2027, 1, 1))


def test_planned_points_count_every_due_day():
    monday, sunday = date(2026, 12, 14), date(2026, 12, 20)
    tasks = [
        task(id="a", rhythm=m.DAILY, duration=10),  # 2 P an 7 Tagen
        task(id="b", weekdays=[5], duration=20),  # 4 P am Samstag
        task(id="c", rhythm=m.MONTHLY, duration=15),  # 3 P, höchstens einmal
        task(id="d", rhythm=m.BIWEEKLY, weekdays=[4], week_parity="even", duration=30),  # KW 51 ist ungerade
        task(id="e", rhythm=m.ON_DEMAND, duration=30),
        task(id="f", rhythm=m.DAILY, duration=5, active=False),
        task(id="g", rhythm=m.DAILY, duration=5, start="2026-12-19"),  # 1 P ab Samstag
    ]
    assert m.planned_points(tasks, monday, sunday) == 14 + 4 + 3 + 2
    assert m.planned_points(tasks, date(2026, 12, 19), sunday) == 4 + 4 + 3 + 2


def test_daily_on_demand_inactive():
    day = date(2026, 12, 16)
    assert m.is_due(task(rhythm=m.DAILY), day)
    assert not m.is_due(task(rhythm=m.ON_DEMAND), day)
    assert not m.is_due(task(rhythm=m.DAILY, active=False), day)


def test_weekly_on_weekday_default_monday():
    saturday, monday = date(2026, 12, 19), date(2026, 12, 21)
    assert m.is_due(task(weekdays=[5]), saturday)
    assert not m.is_due(task(weekdays=[4]), saturday)
    assert m.is_due(task(), monday)


def test_biweekly_parity():
    # 18.12.2026: Freitag in KW 51 (ungerade), 25.12.2026: Freitag in KW 52 (gerade)
    fri_odd, fri_even = date(2026, 12, 18), date(2026, 12, 25)
    even = task(rhythm=m.BIWEEKLY, weekdays=[4], week_parity="even")
    odd = task(rhythm=m.BIWEEKLY, weekdays=[4], week_parity="odd")
    assert m.is_due(even, fri_even) and not m.is_due(even, fri_odd)
    assert m.is_due(odd, fri_odd) and not m.is_due(odd, fri_even)


def test_biweekly_keeps_rhythm_over_53_week_year():
    # 2026 hat KW 53: nach der Kalenderwoche käme „ungerade“ am 1.1. und 8.1. direkt hintereinander
    odd = task(rhythm=m.BIWEEKLY, weekdays=[4], week_parity="odd")
    even = task(rhythm=m.BIWEEKLY, weekdays=[4], week_parity="even")
    fridays = [date(2026, 12, 18) + timedelta(weeks=n) for n in range(6)]
    assert [m.is_due(odd, d) for d in fridays] == [True, False, True, False, True, False]
    assert [m.is_due(even, d) for d in fridays] == [False, True, False, True, False, True]
    assert m.week_number(date(2001, 1, 1)) == 1 and m.week_number(date(2001, 1, 8)) == 2
    # Bis Ende 2026 gleich wie die Kalenderwoche
    for day in (date(2026, 1, 1), date(2026, 6, 15), date(2026, 12, 31)):
        assert m.week_is_even(day) == (day.isocalendar().week % 2 == 0)


def test_monthly_and_longer_from_last_done():
    t = task(rhythm=m.MONTHLY, last_done="2026-11-20")
    assert not m.is_due(t, date(2026, 12, 19))
    assert m.is_due(t, date(2026, 12, 20))
    assert m.is_due(task(rhythm=m.QUARTERLY), date(2026, 12, 20))  # nie erledigt → fällig
    assert not m.is_due(task(rhythm=m.YEARLY, last_done="2026-03-01"), date(2026, 12, 20))
    # mit Wochentag nur an diesem Tag
    assert not m.is_due(task(rhythm=m.MONTHLY, weekdays=[0]), date(2026, 12, 20))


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
        {"weekdays": [7]},
        {"week_parity": "both"},
        {"time_of_day": "night"},
        {"max_postpone_days": -1},
        {"start": "2026-13-01"},
        {"start": "morgen"},
        {"icon": "broom"},
        {"icon": "mdi:"},
        {"icon": 5},
    ],
)
def test_check_task_rejects(bad):
    with pytest.raises(ValueError):
        m.check_task(task(**bad))


def test_check_task_and_person_accept_valid():
    m.check_task(task(rhythm=m.BIWEEKLY, weekdays=[4], week_parity="odd", time_of_day="evening"))
    m.check_task(task(icon="mdi:broom"))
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


def test_preference_factors_average_one():
    tasks = ["a", "b", "c", "d"]
    assert m.preference_factors({}, tasks) == dict.fromkeys(tasks, 1.0)
    assert m.preference_factors({"a": "like"}, []) == {}
    # Alles „lieber nicht“ ändert nichts
    assert m.preference_factors(dict.fromkeys(tasks, "dislike"), tasks) == pytest.approx(dict.fromkeys(tasks, 1.0))
    factors = m.preference_factors({"a": "like", "b": "dislike", "c": "neutral"}, tasks)
    assert sum(factors.values()) / len(factors) == pytest.approx(1.0)
    assert factors["a"] < factors["c"] == factors["d"] < factors["b"]
    # Vorlieben für Aufgaben, die die Person nicht bekommen kann, zählen nicht
    assert m.preference_factors({"x": "like"}, ["a", "b"]) == {"a": 1.0, "b": 1.0}


def test_pick_assignee_with_preferences():
    loads = {"alex": 0.0, "kim": 0.0}
    shares = {"alex": 100.0, "kim": 100.0}
    # Wer mag, bekommt die Aufgabe bei gleicher Last
    assert m.pick_assignee(["alex", "kim"], loads, shares, 10, {"alex": 1.2, "kim": 0.9}) == "kim"
    # Die Wochenlast bleibt die Hauptregel: bei deutlich mehr Last bekommt sie trotzdem jemand anderes
    assert m.pick_assignee(["alex", "kim"], {"alex": 0.0, "kim": 60.0}, shares, 10, {"alex": 1.2, "kim": 0.9}) == "alex"
    assert m.pick_assignee(["alex", "kim"], loads, shares, 10, None) == "alex"


def test_person_preferences_are_checked():
    person = m.Person(id="alex", name="Alex", prefs={"a": "like", "b": "neutral", "c": "dislike"})
    m.check_person(person)
    with pytest.raises(ValueError, match="Vorlieben"):
        m.check_person(m.Person(id="alex", name="Alex", prefs={"a": "love"}))
    assert m.Person.from_dict({"id": "kim", "name": "Kim"}).prefs == {}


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
    person = m.Person.from_dict({"id": "alex", "name": "Alex", "points": 12, "gems": 2})
    assert (person.share, person.calendars, person.buffer, person.load_share) == (100, [], 0, 100)
    assert (person.points, person.stars, person.season_stars, person.pot, person.treasure) == (12, 0, 0, 0, [])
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


def test_follow_ups_are_checked():
    m.check_task(task(then=["b", "c"], then_wait=90))
    m.check_task(task(then=["b"], then_wait=None))  # wartet auf einen Auslöser
    m.check_task(task(then=["b"], then_wait=m.MAX_THEN_WAIT))
    for bad in (
        {"then": ["t"]},  # sich selbst
        {"then": "b"},
        {"then": [""]},
        {"then_wait": -1},
        {"then_wait": m.MAX_THEN_WAIT + 1},
        {"then_wait": 1.5},
        {"then_wait": True},
    ):
        with pytest.raises(ValueError):
            m.check_task(task(**bad))


def test_follow_up_defaults_and_old_data():
    old = m.Task.from_dict({"id": "t", "name": "Beispiel", "rhythm": m.ON_DEMAND, "duration": 5})
    assert (old.then, old.then_wait) == ([], 0)
    occ = m.Occurrence.from_dict({"task_id": "t", "due": "2026-12-16"})
    assert (occ.after, occ.ready_at) == (None, None)


# ------------------------------------------------- Mehrere Wochentage, Frist, eigene Pflicht


def test_several_weekdays():
    workdays = task(weekdays=[0, 1, 2, 3, 4])
    week = [date(2026, 12, 14) + timedelta(days=n) for n in range(7)]  # Montag bis Sonntag
    assert [m.is_due(workdays, d) for d in week] == [True] * 5 + [False] * 2
    two = task(rhythm=m.BIWEEKLY, weekdays=[1, 3], week_parity="odd")  # KW 51 ist ungerade
    assert [m.is_due(two, d) for d in week] == [False, True, False, True, False, False, False]
    assert not any(m.is_due(two, d + timedelta(days=7)) for d in week)
    weekend = task(rhythm=m.MONTHLY, weekdays=[5, 6])
    assert [m.is_due(weekend, d) for d in week] == [False] * 5 + [True] * 2
    # Täglich bleibt täglich
    assert all(m.is_due(task(rhythm=m.DAILY, weekdays=[2]), d) for d in week)
    assert m.planned_points([workdays], week[0], week[-1]) == 10


def test_weekday_list_and_migration():
    assert m.weekday_list(["fri", "mon", 0, "FRI"]) == [0, 4]
    assert m.weekday_list("sat") == [5]
    assert m.weekday_list(None) == m.weekday_list("") == m.weekday_list([]) == []
    with pytest.raises(ValueError):
        m.weekday_list(["someday"])
    old = {"id": "t", "name": "Beispiel", "rhythm": m.WEEKLY, "duration": 10}
    assert m.Task.from_dict({**old, "weekday": 5}).weekdays == [5]
    assert m.Task.from_dict({**old, "weekday": None}).weekdays == []
    assert m.Task.from_dict({**old, "weekday": 5, "weekdays": [1, 2]}).weekdays == [1, 2]
    fresh = m.Task.from_dict(old)
    assert (fresh.weekdays, fresh.deadline_days, fresh.day_calendar, fresh.own_duty) == ([], 0, None, False)


@pytest.mark.parametrize(
    "bad",
    [
        {"weekdays": [1, 1]},
        {"weekdays": "mon"},
        {"deadline_days": -1},
        {"deadline_days": 61},
        {"day_calendar": "sensor.beispiel"},
        {"own_duty": True},
    ],
)
def test_check_task_rejects_new_fields(bad):
    with pytest.raises(ValueError):
        m.check_task(task(**bad))


def test_check_task_accepts_new_fields():
    m.check_task(task(weekdays=[0, 4], deadline_days=6, day_calendar="calendar.beispiel"))
    m.check_task(task(own_duty=True, default_assignee="kim"))


def test_own_duties_add_to_the_goal():
    # Gemeinsame Arbeit wie oben, dazu 10 Punkte eigene Pflichten
    assert m.targets_for(141, 40, 260, 10) == m.Targets(full=32, goal=29, cap=15)
    # Nur eigene Pflichten, ohne Anteil an der Hausarbeit
    assert m.targets_for(141, 0, 260, 10) == m.Targets(full=10, goal=9, cap=5)
    assert m.targets_for(0, 0, 0, 0) == m.NO_TARGETS
    # Aus dem vollen Anteil gerechnet wie aus der Wochenarbeit
    assert m.targets_from_full(32) == m.targets_for(141, 40, 260, 10)
    assert m.targets_from_full(0) == m.NO_TARGETS


def test_profile_counters():
    stats = m.count_done({}, "a", True)
    stats = m.count_done(stats, "a", False)
    stats = m.count_done(stats, "b", True)
    assert stats == {"done": 3, "on_time": 2, "helped": 0, "tasks": {"a": 2, "b": 1}, "done_total": 3}
    stats = m.count_done(stats, "b", True, -1)
    assert stats == {"done": 2, "on_time": 1, "helped": 0, "tasks": {"a": 2}, "done_total": 2}
    # Nie unter null, auch wenn ein Zurücknehmen aus der letzten Saison kommt
    assert m.count_done(m.new_stats(5), "c", True, -1) == {
        "done": 0,
        "on_time": 0,
        "helped": 0,
        "tasks": {},
        "done_total": 4,
    }
    # Für jemand anderen übernommen; Zähler aus älteren Versionen ohne „helped“ gehen auch
    helped = m.count_done({"done": 1, "on_time": 1, "tasks": {"a": 1}, "done_total": 1}, "a", True, helped=True)
    assert (helped["done"], helped["helped"]) == (2, 1)
    assert m.count_done(helped, "a", True, -1, helped=True)["helped"] == 0


def test_points_by_weight():
    task = m.Task(id="t", name="Beispiel", rhythm="daily", duration=20)
    assert m.weighted_points(task) == 4
    assert m.weighted_points(m.Task(id="t", name="B", rhythm="daily", duration=20, point_weight="half")) == 2
    assert m.weighted_points(m.Task(id="t", name="B", rhythm="daily", duration=25, point_weight="half")) == 3
    assert m.weighted_points(m.Task(id="t", name="B", rhythm="daily", duration=5, point_weight="half")) == 1
    assert m.weighted_points(m.Task(id="t", name="B", rhythm="daily", duration=20, point_weight="none")) == 0
    with pytest.raises(ValueError, match="Gewicht"):
        m.check_task(m.Task(id="t", name="B", rhythm="daily", duration=5, point_weight="doppelt"))
    with pytest.raises(ValueError, match="Danke-Satz"):
        m.check_task(m.Task(id="t", name="B", rhythm="daily", duration=5, thanks="x" * 121))


def test_share_by_age():
    birthday = date(2018, 3, 10)
    assert m.age_on(birthday, date(2026, 3, 9)) == 7
    assert m.age_on(birthday, date(2026, 3, 10)) == 8
    assert m.age_on(date(2016, 2, 29), date(2026, 2, 28)) == 9
    assert m.age_on(date(2016, 2, 29), date(2026, 3, 1)) == 10
    assert [m.share_for_age(age) for age in (4, 6, 7, 8, 11, 12, 15, 16, 40)] == [20, 20, 20, 25, 30, 40, 50, 60, 60]
    table = m.parse_age_shares("8:25; 6:20\n 10:30,")
    assert table == ((6, 20), (8, 25), (10, 30))
    assert m.format_age_shares(table) == "6:20, 8:25, 10:30"
    assert m.share_for_age(9, table) == 25
    for bad, match in (("", "mindestens"), ("6-20", "Stufe"), ("6:120", "Anteil"), ("6:20, 6:25", "einmal")):
        with pytest.raises(ValueError, match=match):
            m.parse_age_shares(bad)


def test_person_checks_for_birthday_offset_and_points():
    m.check_person(m.Person(id="p", name="Jo", child=True, birthday="2018-03-10", share_offset=-5))
    with pytest.raises(ValueError, match="Geburtstag"):
        m.check_person(m.Person(id="p", name="Jo", birthday="10.03.2018"))
    with pytest.raises(ValueError, match="Abschlag"):
        m.check_person(m.Person(id="p", name="Jo", share_offset=60))
    with pytest.raises(ValueError, match="Punkte anzeigen"):
        m.check_person(m.Person(id="p", name="Jo", show_points="ja"))


def test_week_record_and_streak():
    score = m.score_week(6, m.targets_from_full(6), 0)
    record = m.week_record(date(2026, 12, 14), 1, score)
    assert record == {"week": "2026-12-14", "season": 1, "points": 6, "goal": 5, "full": 6, "reached": True, "stars": 1}
    missed = {**record, "reached": False}
    assert m.streak([]) == 0
    assert m.streak([record, missed, record, record]) == 2
    assert m.streak([record, record, missed]) == 0


def test_months_and_rules():
    assert not m.is_due(task(rhythm=m.DAILY, months=[5, 6]), date(2026, 12, 19))
    assert m.is_due(task(rhythm=m.DAILY, months=[12]), date(2026, 12, 19))
    rule = m.check_rule({"effect": "set", "entity": "sensor.beispiel", "below": "2"})
    assert rule["below"] == 2 and rule["for_minutes"] == 0
    assert m.rule_fires(rule, "3", "1") and not m.rule_fires(rule, "1", "0")
    assert not m.rule_fires(rule, "unknown", "1") and m.rule_holds(rule, "abc") is None
    state = m.check_rule({"effect": "resolve", "entity": "sensor.beispiel", "to": "an", "from": "aus"})
    assert m.rule_fires(state, "aus", "an") and not m.rule_fires(state, "halb", "an")
    for bad in (
        {"effect": "kaputt", "entity": "sensor.beispiel", "to": "an"},
        {"effect": "set", "entity": "beispiel", "to": "an"},
        {"effect": "set", "entity": "sensor.beispiel", "to": "an", "below": 1},
        {"effect": "set", "entity": "sensor.beispiel", "below": 1, "above": 5},
        {"effect": "set", "entity": "sensor.beispiel", "to": "an", "for_minutes": 2000},
    ):
        with pytest.raises(ValueError):
            m.check_rule(bad)
    assert m.is_away("2026-12-19", None, date(2026, 12, 30))
    assert not m.is_away("2026-12-19", "2026-12-20", date(2026, 12, 21))
