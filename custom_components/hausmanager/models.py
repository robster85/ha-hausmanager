"""Reine Logik des Hausmanagers, ohne Abhängigkeit von Home Assistant.

Hier liegen Datenmodell, Prüfregeln, Fälligkeit und Punkteberechnung, damit
sie ohne laufendes Home Assistant getestet werden können. Inhalte (Personen,
Aufgaben) stehen nie im Code, sie werden in Home Assistant angelegt.
"""

from __future__ import annotations

import calendar
import math
import uuid
from collections.abc import Callable, Iterable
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
# Bezugspunkt der fortlaufenden Wochenzählung für „alle 2 Wochen“ (ein Montag)
WEEK_ANCHOR = date(2001, 1, 1)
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
# Folgeaufgabe, die noch wartet: erst nach einer Wartezeit oder einem Auslöser fällig
WAITING = "waiting"

# Längste Wartezeit bis zu den Folgeaufgaben, in Minuten
MAX_THEN_WAIT = 7 * 24 * 60
# Längste Zeit, die eine Aufgabe nach ihrem Termin hat, bevor sie als überfällig gilt, in Tagen
MAX_DEADLINE_DAYS = 60

MINUTES_PER_POINT = 5
# Zeitaufwand eines einzelnen Termins: höchstens so viele Minuten weniger oder mehr als im Katalog,
# aber nie unter MIN_DURATION (oder die Katalogdauer, wenn die kürzer ist)
MAX_DURATION_CHANGE = 30
MIN_DURATION = 5

# Wochenziel und Bonus, gemessen am vollen Anteil einer Person an der Wochenarbeit
GOAL_PERCENT = 90  # Wochenziel in Prozent des vollen Anteils
BONUS_CAP_PERCENT = 50  # pro Woche zählen höchstens so viel Prozent des Wochenziels als Bonus
# Eine Saison: so viele Wochen mit Arbeit, danach beginnt die Reihe der Edelsteine neu
SEASON_WEEKS = 26
STARS_PER_GEM = 6
# Fürs Profil: so viele abgeschlossene Wochen bleiben je Person im Verlauf, so viele Aufgaben zeigt die Rangliste
HISTORY_WEEKS = 52
# Erledigtes und Übersprungenes bleibt so lange im Verlauf (eine Saison)
ARCHIVE_DAYS = 26 * 7
TOP_TASKS = 5
# Aufgaben „bei Bedarf“ gehen mit ihrem Durchschnitt so vieler Tage in die Wochenarbeit ein.
# Solange weniger als PLAN_MIN_DAYS beobachtet sind, wird durch PLAN_MIN_DAYS geteilt: lieber zu niedrig als zu hoch
PLAN_HISTORY_DAYS = 28
PLAN_MIN_DAYS = 7

GEMS = ("Rubin", "Saphir", "Smaragd", "Amethyst", "Topas", "Diamant")

# Regeln, nach denen der Wochenplan gerechnet ist. Ein gespeicherter Plan mit älteren Regeln wird für die
# laufende Woche neu gerechnet (2: Gewicht je Aufgabe, Anteil nach Alter)
PLAN_RULES = 2

# Wie stark eine Aufgabe zählt; „keine“: nur abhaken, nicht im Wochenziel
WEIGHT_FULL = "full"
WEIGHT_HALF = "half"
WEIGHT_NONE = "none"
POINT_WEIGHTS = {WEIGHT_FULL: 1.0, WEIGHT_HALF: 0.5, WEIGHT_NONE: 0.0}

# Anteil von Kindern nach Alter: (ab Alter, Anteil in Prozent).
# Gilt für Kinder mit Geburtstag; jüngere als die erste Stufe bekommen deren Anteil.
AGE_SHARES = ((6, 20), (8, 25), (10, 30), (12, 40), (14, 50), (16, 60))
MAX_SHARE_OFFSET = 50  # Zu- oder Abschlag auf den Anteil nach Alter, in Prozentpunkten
MAX_THANKS = 120  # Zeichen für den Danke-Satz einer Aufgabe

# Regeln von außen: ein Zustandswechsel setzt eine Aufgabe (Termin entsteht oder ein wartender
# Folgeschritt wird frei) oder löst ihren offenen Termin auf (der Bedarf ist weg)
RULE_SET = "set"
RULE_RESOLVE = "resolve"
RULE_EFFECTS = (RULE_SET, RULE_RESOLVE)
MAX_RULES = 8
MAX_RULE_MINUTES = 24 * 60  # „seit N Minuten“
MAX_LABEL = 40  # Zeichen für den Anzeigenamen einer Regel
RESOLVE_CLAIM_HOURS = 12  # so lange kann man nach dem Auflösen noch sagen, wer es war
INVALID_STATES = ("unknown", "unavailable", "")

# Vorlieben einer Person für eine Aufgabe. Ohne Angabe: noch nicht bewertet, zählt wie egal
LIKE = "like"
NEUTRAL = "neutral"
DISLIKE = "dislike"
PREFERENCES = (LIKE, NEUTRAL, DISLIKE)
# Faktor auf das Verhältnis von Wochenlast zu Anteil: wer eine Aufgabe mag, bekommt sie etwas eher.
# Die Faktoren einer Person werden auf ihren Durchschnitt 1 gebracht. Vorlieben ändern so nur,
# welche Aufgaben jemand bekommt, nicht wie viel: Wer alles „lieber nicht“ wählt, ändert nichts.
PREFERENCE_FACTOR = {LIKE: 0.8, NEUTRAL: 1.0, DISLIKE: 1.3}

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
    points: int = 0  # alle je verdienten Punkte
    # Sterne aus abgeschlossenen Wochen: insgesamt (für das Level) und in der laufenden Saison
    stars: int = 0
    season_stars: int = 0
    pot: int = 0  # Bonustopf in Punkten
    treasure: list[int] = field(default_factory=list)  # Edelsteine je abgeschlossener Saison
    # Automatische Zuteilung
    share: int = 100  # Anteil an der Hausarbeit in Prozent, 0 = nie automatisch
    calendars: list[str] = field(default_factory=list)  # Termine darin = keine Zeit
    buffer: int = 0  # Minuten vor und nach jedem Termin, z. B. für Wege
    load_calendar: str | None = None  # Kalender für Tage mit anderem Anteil
    load_keywords: list[str] = field(default_factory=list)  # Stichworte im Titel
    load_share: int = 100  # Anteil in Prozent des normalen an solchen Tagen
    prefs: dict[str, str] = field(default_factory=dict)  # Aufgabe → like / neutral / dislike
    # Fürs Profil: abgeschlossene Wochen (siehe week_record) und Zähler der laufenden Saison (siehe new_stats)
    history: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    # Geburtstag (ISO-Datum) für den Anteil nach Alter (nur Kinder), Zu- oder Abschlag darauf,
    # und ob die Person Punkte und Sterne sehen will
    birthday: str | None = None
    share_offset: int = 0
    show_points: bool = True
    # Ausgesetzt (z. B. verreist): ab diesem Tag bis einschließlich `away_until` (None: bis auf Weiteres)
    away_from: str | None = None
    away_until: str | None = None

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
    # Wochentage, 0 = Montag … 6 = Sonntag. Wöchentlich und alle 2 Wochen: an diesen Tagen (ohne Angabe Montag),
    # monatlich und länger: nur an einem dieser Tage
    weekdays: list[int] = field(default_factory=list)
    week_parity: str | None = None  # "even" / "odd" (ISO-Kalenderwoche), nur biweekly
    time_of_day: str | None = None  # "morning" / "afternoon" / "evening"
    eligible: list[str] = field(default_factory=list)  # Personen, die infrage kommen; leer = alle
    default_assignee: str | None = None
    max_postpone_days: int = 3
    area: str | None = None  # optional: Bereichs-ID in Home Assistant
    trigger_hint: str | None = None  # freier Text, z. B. was die Aufgabe auslöst
    icon: str | None = None  # Symbol für die Dashboard-Karte, z. B. mdi:broom
    start: str | None = None  # ISO-Datum: vorher nie fällig
    # Folgeaufgaben: werden fällig, wenn diese Aufgabe erledigt ist
    then: list[str] = field(default_factory=list)
    # Minuten bis dahin: 0 = sofort, None = bis ein Auslöser sie freigibt (Knopf, Aktion, Karte)
    then_wait: int | None = 0
    # Tage nach dem Termin, bis zu denen die Aufgabe noch nicht als überfällig gilt (0 = am selben Tag)
    deadline_days: int = 0
    # Nur an Tagen, an denen dieser Kalender einen Termin hat (z. B. nur an Arbeitstagen)
    day_calendar: str | None = None
    # Eigene Pflicht der fest zuständigen Person: zählt nur für ihr Wochenziel, nicht zur gemeinsamen Hausarbeit
    own_duty: bool = False
    # Nicht an Tagen, an denen dieser Kalender einen Termin hat (z. B. Urlaubskalender)
    skip_calendar: str | None = None
    # Nur in diesen Monaten (1 = Januar … 12 = Dezember); leer = das ganze Jahr
    months: list[int] = field(default_factory=list)
    # Regeln von außen, siehe check_rule
    rules: list[dict] = field(default_factory=list)
    # Wie stark die Aufgabe zählt (full / half / none) und ein Satz, der beim Abhaken dankt
    point_weight: str = WEIGHT_FULL
    thanks: str | None = None
    last_done: str | None = None  # ISO-Datum
    active: bool = True
    last_generated: str | None = None  # ISO-Datum des letzten Tages, an dem die Aufgabe fällig wurde

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        data = dict(data)
        # Bis Version 0.8 gab es nur einen Wochentag
        if "weekdays" not in data and "weekday" in data:
            weekday = data.pop("weekday")
            data["weekdays"] = [] if weekday is None else [weekday]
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
    from_family: bool = False  # von der Familienliste aus erledigt und deshalb bei der Person
    prev_last_done: str | None = None  # letzte Erledigung der Aufgabe vor diesem Termin, für Rückgängig
    prev_due: str | None = None  # Fälligkeit vor dem letzten Aufschieben, für Rückgängig
    pulled_from: str | None = None  # auf heute vorgezogen von diesem Tag: dort entsteht kein neuer Termin
    # Stand vor dem Vorziehen eines schon vorhandenen Termins, für Rückgängig. None: beim Vorziehen entstanden
    pull_prev: dict | None = None
    after: str | None = None  # Folgeaufgabe: der erledigte Termin, aus dem sie entstanden ist
    ready_at: str | None = None  # wartet bis zu diesem Zeitpunkt (ISO); None: bis zum Auslöser
    on_time: bool | None = None  # erledigt bis zum Ende der Zeit dafür; None: nicht erledigt oder ohne Person
    reason: str | None = None  # von einer Regel gesetzt: ihr Anzeigename
    resolved_at: str | None = None  # von einer Regel aufgelöst (ISO-Zeitpunkt); danach kann man sagen, wer es war
    # Zeitaufwand nur für diesen Termin (Minuten); None: der Wert aus dem Katalog
    duration: int | None = None
    duration_at: str | None = None  # wann zuletzt korrigiert (ISO-Zeitpunkt), für den Verlauf
    duration_user: str | None = None  # wer korrigiert hat: Benutzer-ID in Home Assistant, für den Verlauf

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
    if not isinstance(task.weekdays, list) or not all(_is_int(d) and d in range(7) for d in task.weekdays):
        raise ValueError("Wochentage müssen zwischen 0 (Montag) und 6 (Sonntag) liegen")
    if len(set(task.weekdays)) != len(task.weekdays):
        raise ValueError("Jeder Wochentag darf nur einmal vorkommen")
    if task.week_parity is not None and task.week_parity not in WEEK_PARITIES:
        raise ValueError("Die Kalenderwoche muss 'even' oder 'odd' sein")
    if task.time_of_day is not None and task.time_of_day not in TIMES_OF_DAY:
        raise ValueError(f"Unbekannte Tageszeit: {task.time_of_day}")
    if not isinstance(task.max_postpone_days, int) or task.max_postpone_days < 0:
        raise ValueError("Der maximale Aufschub darf nicht negativ sein")
    if task.start is not None:
        try:
            date.fromisoformat(task.start)
        except (TypeError, ValueError) as err:
            raise ValueError("Das Startdatum muss als JJJJ-MM-TT angegeben werden") from err
    if task.icon is not None and (not isinstance(task.icon, str) or ":" not in task.icon.strip(":")):
        raise ValueError("Das Symbol muss z. B. als mdi:broom angegeben werden")
    if not isinstance(task.then, list) or not all(isinstance(t, str) and t for t in task.then):
        raise ValueError("Folgeaufgaben müssen als Liste von Aufgaben-IDs angegeben werden")
    if task.id in task.then:
        raise ValueError("Eine Aufgabe kann nicht ihre eigene Folgeaufgabe sein")
    if task.then_wait is not None and (not _is_int(task.then_wait) or not 0 <= task.then_wait <= MAX_THEN_WAIT):
        raise ValueError(f"Die Wartezeit muss zwischen 0 und {MAX_THEN_WAIT} Minuten liegen")
    if not _is_int(task.deadline_days) or not 0 <= task.deadline_days <= MAX_DEADLINE_DAYS:
        raise ValueError(f"Die Zeit dafür muss zwischen 0 und {MAX_DEADLINE_DAYS} Tagen liegen")
    if task.day_calendar is not None and not str(task.day_calendar).startswith("calendar."):
        raise ValueError("Der Kalender für die Tage muss eine calendar.*-Entität sein")
    if task.own_duty and not task.default_assignee:
        raise ValueError("Eine eigene Pflicht braucht eine fest zuständige Person")
    if task.point_weight not in POINT_WEIGHTS:
        raise ValueError("Das Gewicht der Punkte muss full, half oder none sein")
    if task.thanks is not None and (not isinstance(task.thanks, str) or len(task.thanks) > MAX_THANKS):
        raise ValueError(f"Der Danke-Satz darf höchstens {MAX_THANKS} Zeichen haben")
    if task.skip_calendar is not None and not str(task.skip_calendar).startswith("calendar."):
        raise ValueError("Der Kalender für freie Tage muss eine calendar.*-Entität sein")
    if not isinstance(task.months, list) or not all(_is_int(m) and 1 <= m <= 12 for m in task.months):
        raise ValueError("Monate müssen zwischen 1 und 12 liegen")
    if len(set(task.months)) != len(task.months):
        raise ValueError("Jeder Monat darf nur einmal vorkommen")
    if not isinstance(task.rules, list) or len(task.rules) > MAX_RULES:
        raise ValueError(f"Eine Aufgabe kann höchstens {MAX_RULES} Regeln haben")
    task.rules = [check_rule(rule) for rule in task.rules]
    if task.rhythm != ON_DEMAND and any(r["effect"] == RULE_SET for r in task.rules):
        raise ValueError("Nur Aufgaben „bei Bedarf“ können von außen gesetzt werden")


def check_rule(rule: object) -> dict:
    """Eine Regel prüfen und vollständig zurückgeben.

    {effect: set | resolve, entity, label?, for_minutes?, dann entweder to (Zustand, optional from)
    oder below / above (Zahl, wie bei numeric_state: echt kleiner / größer)}
    """
    if not isinstance(rule, dict):
        raise ValueError("Eine Regel muss ein Objekt sein")
    effect = rule.get("effect")
    if effect not in RULE_EFFECTS:
        raise ValueError("Die Wirkung einer Regel muss set oder resolve sein")
    entity = rule.get("entity")
    if not isinstance(entity, str) or "." not in entity.strip(".") or " " in entity:
        raise ValueError("Eine Regel braucht eine Entität, z. B. sensor.beispiel")
    to, from_ = _opt_text(rule.get("to")), _opt_text(rule.get("from"))
    below, above = _opt_number(rule.get("below")), _opt_number(rule.get("above"))
    if (to is None) == (below is None and above is None):
        raise ValueError("Eine Regel braucht entweder einen Zustand (to) oder eine Schwelle (below/above)")
    if from_ is not None and to is None:
        raise ValueError("„from“ gibt es nur zusammen mit einem Zustand (to)")
    if below is not None and above is not None and above >= below:
        raise ValueError("Bei below und above muss above kleiner als below sein")
    minutes = rule.get("for_minutes") or 0
    if not _is_int(minutes) or not 0 <= minutes <= MAX_RULE_MINUTES:
        raise ValueError(f"Die Dauer einer Regel muss zwischen 0 und {MAX_RULE_MINUTES} Minuten liegen")
    label = _opt_text(rule.get("label"))
    if label is not None and len(label) > MAX_LABEL:
        raise ValueError(f"Der Name einer Regel darf höchstens {MAX_LABEL} Zeichen haben")
    return {
        "effect": effect,
        "entity": entity.strip(),
        "to": to,
        "from": from_,
        "below": below,
        "above": above,
        "for_minutes": minutes,
        "label": label,
    }


def _opt_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ValueError("Zustände und Namen in Regeln müssen Text sein")
    text = str(value).strip()
    return text or None


def _opt_number(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("Schwellen müssen Zahlen sein")
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError("Schwellen müssen Zahlen sein") from err
    if math.isnan(number) or math.isinf(number):
        raise ValueError("Schwellen müssen Zahlen sein")
    return int(number) if number.is_integer() else number


def rule_holds(rule: dict, state: str | None) -> bool | None:
    """Ob ein Zustand die Bedingung der Regel erfüllt.

    None: Zustand ungültig (unbekannt, nicht verfügbar, keine Zahl).
    """
    if state is None or state in INVALID_STATES:
        return None
    if rule.get("to") is not None:
        return state == rule["to"]
    try:
        value = float(state)
    except ValueError:
        return None
    if rule.get("below") is not None and not value < rule["below"]:
        return False
    return not (rule.get("above") is not None and not value > rule["above"])


def rule_fires(rule: dict, old: str | None, new: str | None) -> bool:
    """Ob ein Wechsel von `old` nach `new` die Regel auslöst: aus einem gültigen Zustand ohne Bedingung hinein.

    Wechsel aus oder nach unbekannt / nicht verfügbar zählen nicht, sonst löst jeder Neustart aus.
    """
    if rule_holds(rule, new) is not True or rule_holds(rule, old) is not False:
        return False
    return rule.get("from") is None or old == rule["from"]


def is_away(away_from: str | None, away_until: str | None, day: date) -> bool:
    """Ob ein Aussetzen von `away_from` bis einschließlich `away_until` (None: offen) den Tag umfasst."""
    if away_from is None or day.isoformat() < away_from:
        return False
    return away_until is None or day.isoformat() <= away_until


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
    for value in (person.away_from, person.away_until):
        if value is not None:
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError) as err:
                raise ValueError("Daten fürs Aussetzen müssen als JJJJ-MM-TT angegeben werden") from err
    if not all(isinstance(k, str) and k.strip() for k in person.load_keywords):
        raise ValueError("Stichworte dürfen nicht leer sein")
    if not isinstance(person.prefs, dict) or not all(
        isinstance(k, str) and v in PREFERENCES for k, v in person.prefs.items()
    ):
        raise ValueError("Vorlieben müssen like, neutral oder dislike sein")
    if person.birthday is not None:
        try:
            date.fromisoformat(person.birthday)
        except (TypeError, ValueError) as err:
            raise ValueError("Der Geburtstag muss als JJJJ-MM-TT angegeben werden") from err
    if not _is_int(person.share_offset) or not -MAX_SHARE_OFFSET <= person.share_offset <= MAX_SHARE_OFFSET:
        raise ValueError(f"Der Zu- oder Abschlag muss zwischen -{MAX_SHARE_OFFSET} und {MAX_SHARE_OFFSET} liegen")
    if not isinstance(person.show_points, bool):
        raise ValueError("„Punkte anzeigen“ muss true oder false sein")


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


def weekday_list(value: object) -> list[int]:
    """Wochentage als sortierte Liste 0…6, aus Namen ('mon'…'sun') oder Zahlen. Ein einzelner Wert geht auch."""
    if value is None or value == "":
        return []
    items = value if isinstance(value, (list, tuple, set)) else [value]
    return sorted({index for item in items if (index := weekday_index(item)) is not None})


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


# ------------------------------------------------- Punkte, Sterne, Edelsteine


def points_for(duration_minutes: int) -> int:
    """1 Punkt pro angefangene 5 Minuten, mindestens 1."""
    return max(1, math.ceil(duration_minutes / MINUTES_PER_POINT))


def weighted_points(task: Task, minutes: int | None = None) -> int:
    """Punkte einer Aufgabe nach ihrem Gewicht: halb zählt die halbe Dauer, keine gar nicht.

    `minutes`: Zeitaufwand dieses einen Termins statt der Dauer aus dem Katalog.
    """
    weight = POINT_WEIGHTS.get(task.point_weight, 1.0)
    if weight <= 0:
        return 0
    return points_for(math.ceil((task.duration if minutes is None else minutes) * weight))


def duration_bounds(base: int) -> tuple[int, int]:
    """Wie weit sich der Zeitaufwand eines Termins korrigieren lässt: höchstens 30 Minuten weniger oder mehr."""
    low = max(min(base, MIN_DURATION), base - MAX_DURATION_CHANGE)
    return low, base + MAX_DURATION_CHANGE


def age_on(birthday: date, day: date) -> int:
    """Alter in ganzen Jahren an `day`."""
    return day.year - birthday.year - ((day.month, day.day) < (birthday.month, birthday.day))


def share_for_age(age: int, table: tuple[tuple[int, int], ...] = AGE_SHARES) -> int:
    """Anteil nach der Alterstabelle: die letzte Stufe, deren Alter erreicht ist (jünger: die erste)."""
    share = table[0][1]
    for min_age, value in table:
        if age >= min_age:
            share = value
    return share


def parse_age_shares(text: str) -> tuple[tuple[int, int], ...]:
    """Alterstabelle aus Text wie „6:20, 8:25, 10:30“. Wirft ValueError mit verständlicher Meldung."""
    table = []
    for part in str(text).replace(";", ",").replace("\n", ",").split(","):
        if not part.strip():
            continue
        age, sep, share = part.partition(":")
        try:
            row = (int(age.strip()), int(share.strip()))
        except ValueError as err:
            raise ValueError(f"„{part.strip()}“ ist keine Stufe wie 8:25") from err
        if not sep or not 0 <= row[0] <= 99 or not 0 <= row[1] <= 100:
            raise ValueError(f"„{part.strip()}“: Alter 0 bis 99, Anteil 0 bis 100")
        table.append(row)
    if not table:
        raise ValueError("Die Alterstabelle braucht mindestens eine Stufe")
    ages = [age for age, _ in table]
    if len(set(ages)) != len(ages):
        raise ValueError("Jedes Alter darf nur einmal vorkommen")
    return tuple(sorted(table))


def format_age_shares(table: tuple[tuple[int, int], ...]) -> str:
    return ", ".join(f"{age}:{share}" for age, share in table)


def round_half_up(value: float) -> int:
    """Kaufmännisch runden (2,5 wird 3), anders als round()."""
    return math.floor(value + 0.5)


def level_for(stars: int) -> int:
    """Level ab 1. Jedes Level braucht einen Stern mehr: Level 2 bei 2 Sternen, 3 bei 5, 4 bei 9 …"""
    level = 1
    while stars >= (level + 1) * (level + 2) // 2 - 1:
        level += 1
    return level


def gems_for(stars: int) -> int:
    """Edelsteine einer Saison: einer je STARS_PER_GEM Sterne, höchstens so viele, wie es Sorten gibt."""
    return min(len(GEMS), max(0, stars) // STARS_PER_GEM)


def new_stats(done_total: int = 0) -> dict:
    """Zähler einer Saison fürs Profil: erledigt, davon pünktlich, für andere übernommen, je Aufgabe.

    done_total zählt über alle Saisons.
    """
    return {"done": 0, "on_time": 0, "helped": 0, "tasks": {}, "done_total": done_total}


def count_done(stats: dict, task_id: str, on_time: bool, sign: int = 1, helped: bool = False) -> dict:
    """Ein Erledigen zählen (sign 1) oder zurücknehmen (sign -1). Nie unter null."""
    stats = {**new_stats(), **stats}
    tasks = dict(stats["tasks"])
    tasks[task_id] = max(0, tasks.get(task_id, 0) + sign)
    if not tasks[task_id]:
        del tasks[task_id]
    return {
        "done": max(0, stats["done"] + sign),
        "on_time": max(0, stats["on_time"] + (sign if on_time else 0)),
        "helped": max(0, stats["helped"] + (sign if helped else 0)),
        "tasks": tasks,
        "done_total": max(0, stats["done_total"] + sign),
    }


def week_record(monday: date, season: int, score: WeekScore) -> dict:
    """Ein Eintrag im Verlauf einer Person: wie die Woche ab `monday` ausging."""
    return {
        "week": monday.isoformat(),
        "season": season,
        "points": score.points,
        "goal": score.goal,
        "full": score.full,
        "reached": score.reached,
        "stars": score.stars,
    }


def streak(history: list[dict]) -> int:
    """Wochen in Folge mit erreichtem Ziel, von der letzten abgeschlossenen Woche rückwärts."""
    count = 0
    for week in reversed(history):
        if not week.get("reached"):
            break
        count += 1
    return count


def gem_name(count: int) -> str | None:
    """Der höchste Edelstein bei `count` Edelsteinen (1 = der erste), ohne Edelstein None."""
    return GEMS[min(count, len(GEMS)) - 1] if count > 0 else None


@dataclass(frozen=True)
class Targets:
    """Was eine Person in einer Woche schaffen soll, in Punkten."""

    full: int  # voller Anteil an der Wochenarbeit; erst darüber zählt Bonus
    goal: int  # Wochenziel, etwas unter dem vollen Anteil
    cap: int  # so viele Bonuspunkte zählen pro Woche höchstens


NO_TARGETS = Targets(0, 0, 0)


def targets_for(total: float, share: float, shares_sum: float, own: int = 0) -> Targets:
    """Ziele einer Person aus der Wochenarbeit `total`, ihrem Anteil daran und ihren eigenen Pflichten `own`."""
    shared = round_half_up(total * share / shares_sum) if total > 0 and share > 0 and shares_sum > 0 else 0
    return targets_from_full(shared + max(0, own))


def targets_from_full(full: int) -> Targets:
    """Wochenziel und Bonusgrenze zum vollen Anteil."""
    if full <= 0:
        return NO_TARGETS
    goal = max(1, round_half_up(full * GOAL_PERCENT / 100))
    return Targets(full=full, goal=goal, cap=max(1, round_half_up(goal * BONUS_CAP_PERCENT / 100)))


@dataclass(frozen=True)
class WeekScore:
    """Stand einer Woche: Ziel erreicht, Bonus, Sterne."""

    points: int
    goal: int
    full: int
    cap: int
    reached: bool
    extra: int  # Bonuspunkte dieser Woche
    capped: bool  # mehr Bonus gibt es diese Woche nicht
    bonus: int  # Bonussterne, die der Topf hergibt
    pot: int  # was danach im Topf bleibt
    stars: int  # Sterne dieser Woche: Ziel plus Bonus


def score_week(points: int, targets: Targets, pot: int) -> WeekScore:
    """Wochenziel erreicht gibt einen Stern. Punkte über dem vollen Anteil füllen den Bonustopf,
    pro Woche bis zur Grenze; ein ganzes Wochenziel im Topf ergibt einen Bonusstern.
    """
    goal = targets.goal
    pot = max(0, pot)
    reached = goal > 0 and points >= goal
    over = points - targets.full
    extra = min(max(0, over), targets.cap) if reached else 0
    raw = pot + extra
    bonus = raw // goal if goal > 0 else 0
    return WeekScore(
        points=points,
        goal=goal,
        full=targets.full,
        cap=targets.cap,
        reached=reached,
        extra=extra,
        capped=reached and over >= targets.cap,
        bonus=bonus,
        pot=raw - bonus * goal,
        stars=(1 if reached else 0) + bonus,
    )


# ---------------------------------------------------------------- Fälligkeit


def add_months(day: date, months: int) -> date:
    """Monate addieren, das Monatsende wird gekappt (31.01. + 1 = 28./29.02.)."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def is_due(task: Task, day: date) -> bool:
    """Ob für `task` an `day` ein neuer Termin entstehen soll.

    Feste Rhythmen hängen an den Wochentagen (ohne Angabe: Montag), monatliche und
    längere am Abstand zur letzten Erledigung. „Bei Bedarf“ entsteht nie von
    selbst, sondern nur über einen Auslöser.
    """
    if not task.active or task.rhythm == ON_DEMAND:
        return False
    if task.start is not None and day.isoformat() < task.start:
        return False
    if task.months and day.month not in task.months:
        return False
    if task.rhythm == DAILY:
        return True

    weekdays = task.weekdays or [0]
    if task.rhythm == WEEKLY:
        return day.weekday() in weekdays
    if task.rhythm == BIWEEKLY:
        if day.weekday() not in weekdays:
            return False
        parity = task.week_parity or "even"
        return week_is_even(day) == (parity == "even")

    months = MONTH_INTERVALS.get(task.rhythm)
    if months is None:
        return False
    if task.weekdays and day.weekday() not in task.weekdays:
        return False
    if task.last_done is None:
        return True
    return day >= add_months(date.fromisoformat(task.last_done), months)


def week_number(day: date) -> int:
    """Fortlaufende Wochennummer: Woche 1 beginnt am Montag, 1. Januar 2001.

    Anders als die Kalenderwoche springt sie zum Jahreswechsel nicht zurück, so bleibt
    „alle 2 Wochen“ auch nach einem Jahr mit 53 Kalenderwochen im Takt. Bis Ende 2026
    stimmt ihre Parität mit der Kalenderwoche überein.
    """
    return (day - WEEK_ANCHOR).days // 7 + 1


def week_is_even(day: date) -> bool:
    """Ob `day` in einer geraden Woche liegt (fortlaufend gezählt, siehe `week_number`)."""
    return week_number(day) % 2 == 0


def planned_points(
    tasks: Iterable[Task],
    first: date,
    last: date,
    due: Callable[[Task, date], bool] = is_due,
    points: Callable[[Task], int] | None = None,
) -> int:
    """Punkte der Aufgaben mit festem Rhythmus, die von `first` bis `last` anfallen.

    Täglich, wöchentlich und alle 2 Wochen zählt jeder fällige Tag, monatlich und
    länger höchstens einmal, weil bis zur Erledigung kein neuer Termin entsteht.
    """
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    total = 0
    for task in tasks:
        count = sum(1 for day in days if due(task, day))
        if task.rhythm in MONTH_INTERVALS:
            count = min(count, 1)
        total += count * (points(task) if points else task.points)
    return total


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


def preference_factors(prefs: dict[str, str], task_ids: Iterable[str]) -> dict[str, float]:
    """Faktoren einer Person für die Aufgaben, die sie bekommen kann, im Durchschnitt 1."""
    raw = {task_id: PREFERENCE_FACTOR[prefs.get(task_id, NEUTRAL)] for task_id in task_ids}
    if not raw:
        return {}
    mean = sum(raw.values()) / len(raw)
    return {task_id: value / mean for task_id, value in raw.items()}


def pick_assignee(
    candidates: list[str],
    loads: dict[str, float],
    shares: dict[str, float],
    duration: int,
    factors: dict[str, float] | None = None,
) -> str | None:
    """Wer die Aufgabe bekommt: die Person mit der kleinsten Last im Verhältnis zum Anteil.

    `loads` sind die Minuten der Woche, `shares` die Anteile (0 = nie), `factors`
    die Vorlieben (unter 1 = mag die Aufgabe). Bei Gleichstand gewinnt die
    geringere Last, dann die Reihenfolge der Kandidaten.
    """
    best: tuple[float, float, int] | None = None
    chosen = None
    for index, person in enumerate(candidates):
        share = shares.get(person, 0)
        if share <= 0:
            continue
        load = loads.get(person, 0)
        factor = factors.get(person, 1.0) if factors else 1.0
        key = ((load + duration) / share * factor, load, index)
        if best is None or key < best:
            best, chosen = key, person
    return chosen
