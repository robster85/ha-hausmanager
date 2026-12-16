"""Reine Logik des Hausmanagers, ohne Abhängigkeit von Home Assistant.

Hier liegen Datenmodell, Prüfregeln, Fälligkeit und Punkteberechnung, damit
sie ohne laufendes Home Assistant getestet werden können. Inhalte (Personen,
Aufgaben) stehen nie im Code, sie werden in Home Assistant angelegt.
"""

from __future__ import annotations

import calendar
import math
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo

# Rhythmen
DAILY = "daily"
WEEKLY = "weekly"
BIWEEKLY = "biweekly"
MONTHLY = "monthly"
QUARTERLY = "quarterly"
HALF_YEARLY = "half_yearly"
YEARLY = "yearly"
ON_DEMAND = "on_demand"

RHYTHMS = (DAILY, WEEKLY, BIWEEKLY, MONTHLY, QUARTERLY, HALF_YEARLY, YEARLY, ON_DEMAND)

# Rhythmen, die nach Monaten seit der letzten Erledigung fällig werden
MONTH_INTERVALS = {MONTHLY: 1, QUARTERLY: 3, HALF_YEARLY: 6, YEARLY: 12}

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEK_PARITIES = ("even", "odd")
TIMES_OF_DAY = ("morning", "afternoon", "evening")

# Zeitfenster der Tageszeiten (lokale Zeit). Wer darin einen Kalendertermin hat,
# bekommt an diesem Tag keine Aufgabe dieser Tageszeit.
TIME_WINDOWS = {
    "morning": (time(6, 30), time(9, 0)),
    "afternoon": (time(14, 0), time(18, 0)),
    "evening": (time(18, 0), time(21, 0)),
}
# Aufgaben „bei Bedarf“: frei sein muss man in den nächsten Stunden
ON_DEMAND_WINDOW = timedelta(hours=2)
MAX_BUFFER = 240  # Minuten

# Status eines fälligen Termins
OPEN = "open"
DONE = "done"
SKIPPED = "skipped"

MINUTES_PER_POINT = 5
FIREWORKS_EVERY = 10
GEM_EVERY = 50
POINTS_PER_LEVEL = 100

GEMS = ("Rubin", "Saphir", "Smaragd", "Amethyst", "Topas", "Diamant")

DEFAULT_COLOR = "#2196f3"
DEFAULT_CATEGORY = "Allgemein"


def _known_fields(cls, data: dict) -> dict:
    return {k: v for k, v in data.items() if k in cls.__dataclass_fields__}


@dataclass
class Person:
    """Ein Mitglied des Haushalts."""

    id: str
    name: str
    child: bool = False
    color: str = DEFAULT_COLOR
    person_entity: str | None = None  # optional: verknüpfte person.*-Entität
    points: int = 0
    gems: int = 0
    # Automatische Zuteilung
    share: int = 100  # Anteil an der Hausarbeit in Prozent, 0 = nie automatisch
    calendars: list[str] = field(default_factory=list)  # Termine darin = keine Zeit
    buffer: int = 0  # Minuten vor und nach jedem Termin, z. B. für Wege
    load_calendar: str | None = None  # Kalender für Tage mit anderem Anteil
    load_keywords: list[str] = field(default_factory=list)  # Stichworte im Titel
    load_share: int = 100  # Anteil in Prozent des normalen an solchen Tagen

    @classmethod
    def from_dict(cls, data: dict) -> Person:
        return cls(**_known_fields(cls, data))

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Task:
    """Eine Aufgabe aus dem Katalog."""

    id: str
    name: str
    rhythm: str
    duration: int  # Minuten
    category: str = DEFAULT_CATEGORY
    weekday: int | None = None  # 0 = Montag … 6 = Sonntag
    week_parity: str | None = None  # "even" / "odd" (ISO-Kalenderwoche), nur biweekly
    time_of_day: str | None = None  # "morning" / "afternoon" / "evening"
    eligible: list[str] = field(default_factory=list)  # Personen, die infrage kommen; leer = alle
    default_assignee: str | None = None
    max_postpone_days: int = 3
    area: str | None = None  # optional: Bereichs-ID in Home Assistant
    trigger_hint: str | None = None  # freier Text, z. B. was die Aufgabe auslöst
    last_done: str | None = None  # ISO-Datum
    active: bool = True
    last_generated: str | None = None  # ISO-Datum des letzten Tages, an dem die Aufgabe fällig wurde

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        return cls(**_known_fields(cls, data))

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def points(self) -> int:
        return points_for(self.duration)


@dataclass
class Occurrence:
    """Ein fälliger Termin einer Aufgabe."""

    task_id: str
    due: str  # ISO-Datum
    assignee: str | None = None  # None = Familienliste
    status: str = OPEN
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    postponed: int = 0  # bereits aufgeschobene Tage
    done_by: str | None = None
    done_at: str | None = None
    points: int = 0
    manual: bool = False  # von Hand zugeteilt: die Automatik lässt ihn in Ruhe
    prev_last_done: str | None = None  # letzte Erledigung der Aufgabe vor diesem Termin, für Rückgängig

    @classmethod
    def from_dict(cls, data: dict) -> Occurrence:
        return cls(**_known_fields(cls, data))

    def as_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------- Prüfung


def check_task(task: Task) -> None:
    """Wirft ValueError mit verständlicher Meldung, wenn die Aufgabe ungültig ist."""
    if not str(task.name).strip():
        raise ValueError("Die Aufgabe braucht einen Namen")
    if task.rhythm not in RHYTHMS:
        raise ValueError(f"Unbekannter Rhythmus: {task.rhythm}")
    if not isinstance(task.duration, int) or isinstance(task.duration, bool) or task.duration < 1:
        raise ValueError("Die Dauer muss eine ganze Zahl von mindestens 1 Minute sein")
    if task.weekday is not None and task.weekday not in range(7):
        raise ValueError("Der Wochentag muss zwischen 0 (Montag) und 6 (Sonntag) liegen")
    if task.week_parity is not None and task.week_parity not in WEEK_PARITIES:
        raise ValueError("Die Kalenderwoche muss 'even' oder 'odd' sein")
    if task.time_of_day is not None and task.time_of_day not in TIMES_OF_DAY:
        raise ValueError(f"Unbekannte Tageszeit: {task.time_of_day}")
    if not isinstance(task.max_postpone_days, int) or task.max_postpone_days < 0:
        raise ValueError("Der maximale Aufschub darf nicht negativ sein")


def check_person(person: Person) -> None:
    if not str(person.name).strip():
        raise ValueError("Die Person braucht einen Namen")
    if not _is_hex_color(person.color):
        raise ValueError("Die Farbe muss als #rrggbb angegeben werden")
    for label, value in (("Anteil", person.share), ("Anteil an besonderen Tagen", person.load_share)):
        if not _is_int(value) or not 0 <= value <= 100:
            raise ValueError(f"{label} muss zwischen 0 und 100 Prozent liegen")
    if not _is_int(person.buffer) or not 0 <= person.buffer <= MAX_BUFFER:
        raise ValueError(f"Der Puffer muss zwischen 0 und {MAX_BUFFER} Minuten liegen")
    if not all(isinstance(c, str) and c.startswith("calendar.") for c in person.calendars):
        raise ValueError("Kalender müssen calendar.*-Entitäten sein")
    if person.load_calendar is not None and not str(person.load_calendar).startswith("calendar."):
        raise ValueError("Der Kalender für besondere Tage muss eine calendar.*-Entität sein")
    if not all(isinstance(k, str) and k.strip() for k in person.load_keywords):
        raise ValueError("Stichworte dürfen nicht leer sein")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_hex_color(value: str) -> bool:
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
    except ValueError:
        return False
    return True


def weekday_index(value: int | str | None) -> int | None:
    """'mon'…'sun' oder 0…6 in 0…6 umwandeln."""
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.lower() in WEEKDAYS:
        return WEEKDAYS.index(value.lower())
    try:
        index = int(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"Unbekannter Wochentag: {value}") from err
    if index not in range(7):
        raise ValueError(f"Unbekannter Wochentag: {value}")
    return index


# ------------------------------------------------------------- Punkte, Level


def points_for(duration_minutes: int) -> int:
    """1 Punkt pro angefangene 5 Minuten, mindestens 1."""
    return max(1, math.ceil(duration_minutes / MINUTES_PER_POINT))


def level_for(points: int) -> int:
    """Level ab 1, alle 100 Punkte eins höher."""
    return 1 + max(0, points) // POINTS_PER_LEVEL


def milestones(before: int, after: int) -> dict:
    """Welche Effekte beim Sprung von `before` auf `after` Punkte fällig sind."""
    if after <= before:
        return {"fireworks": False, "gems": 0}
    return {
        "fireworks": after // FIREWORKS_EVERY > before // FIREWORKS_EVERY,
        "gems": after // GEM_EVERY - before // GEM_EVERY,
    }


def gem_name(index: int) -> str:
    """Name des n-ten Edelsteins (ab 0), die Typen wechseln reihum."""
    return GEMS[index % len(GEMS)]


# ---------------------------------------------------------------- Fälligkeit


def add_months(day: date, months: int) -> date:
    """Monate addieren, das Monatsende wird gekappt (31.01. + 1 = 28./29.02.)."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def is_due(task: Task, day: date) -> bool:
    """Ob für `task` an `day` ein neuer Termin entstehen soll.

    Feste Rhythmen hängen am Wochentag (ohne Angabe: Montag), monatliche und
    längere am Abstand zur letzten Erledigung. „Bei Bedarf“ entsteht nie von
    selbst, sondern nur über einen Auslöser.
    """
    if not task.active or task.rhythm == ON_DEMAND:
        return False
    if task.rhythm == DAILY:
        return True

    weekday = task.weekday if task.weekday is not None else 0
    if task.rhythm == WEEKLY:
        return day.weekday() == weekday
    if task.rhythm == BIWEEKLY:
        if day.weekday() != weekday:
            return False
        parity = task.week_parity or "even"
        week_is_even = day.isocalendar().week % 2 == 0
        return week_is_even == (parity == "even")

    months = MONTH_INTERVALS.get(task.rhythm)
    if months is None:
        return False
    if task.weekday is not None and day.weekday() != task.weekday:
        return False
    if task.last_done is None:
        return True
    return day >= add_months(date.fromisoformat(task.last_done), months)


def can_postpone(task: Task, occ: Occurrence, days: int) -> bool:
    """Aufschieben ist nur bis zum Maximum der Aufgabe erlaubt."""
    return days > 0 and occ.status == OPEN and occ.postponed + days <= task.max_postpone_days


# ------------------------------------------------------------------ Zuteilung


def window_for(day: date, time_of_day: str | None, tz: tzinfo) -> tuple[datetime, datetime] | None:
    """Zeitfenster einer Tageszeit an einem Tag, oder None ohne Tageszeit."""
    if time_of_day not in TIME_WINDOWS:
        return None
    start, end = TIME_WINDOWS[time_of_day]
    return datetime.combine(day, start, tz), datetime.combine(day, end, tz)


def is_busy(events: list[tuple[datetime, datetime]], start: datetime, end: datetime, buffer_minutes: int = 0) -> bool:
    """Ob ein Termin (mit Puffer davor und danach) das Zeitfenster berührt."""
    pad = timedelta(minutes=buffer_minutes)
    return any(ev_start - pad < end and ev_end + pad > start for ev_start, ev_end in events)


def matches_keyword(text: str | None, keywords: list[str]) -> bool:
    """Ob einer der Begriffe im Text vorkommt, ohne Groß- und Kleinschreibung."""
    text = (text or "").casefold()
    return any(k.strip().casefold() in text for k in keywords if k.strip())


def pick_assignee(
    candidates: list[str], loads: dict[str, float], shares: dict[str, float], duration: int
) -> str | None:
    """Wer die Aufgabe bekommt: die Person mit der kleinsten Last im Verhältnis zum Anteil.

    `loads` sind die Minuten der Woche, `shares` die Anteile (0 = nie). Bei
    Gleichstand gewinnt die geringere Last, dann die Reihenfolge der Kandidaten.
    """
    best: tuple[float, float, int] | None = None
    chosen = None
    for index, person in enumerate(candidates):
        share = shares.get(person, 0)
        if share <= 0:
            continue
        load = loads.get(person, 0)
        key = ((load + duration) / share, load, index)
        if best is None or key < best:
            best, chosen = key, person
    return chosen
