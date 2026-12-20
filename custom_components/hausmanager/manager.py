"""Zentrale Verwaltung: Speicher, Personen, Aufgaben, Tagesplan, Punkte."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import astuple, replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_point_in_time, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
    AWAY_DAYS_KEEP,
    CONF_AGE_SHARES,
    CONF_AUTO_ASSIGN,
    CONF_EXPERIENCES,
    CONF_HOUSEHOLD_ENTITY,
    CONF_HOUSEHOLD_STATE,
    EVENT_TASK_COMPLETED,
    EVENT_TASK_RELEASED,
    EVENT_TASK_RESOLVED,
    EVENT_TASK_UNDONE,
    FAMILY_LIST,
    KEEP_DONE_DAYS,
    PREVIEW_DAYS,
    PULL_MAX_DAYS,
    RELOAD_DELAY,
    SIGNAL_BOARD,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .models import (
    AGE_SHARES,
    ARCHIVE_DAYS,
    DAILY,
    DONE,
    HISTORY_WEEKS,
    MAX_BUFFER,
    NO_TARGETS,
    ON_DEMAND,
    ON_DEMAND_WINDOW,
    OPEN,
    PLAN_HISTORY_DAYS,
    PLAN_MIN_DAYS,
    PLAN_RULES,
    PREFERENCES,
    RESOLVE_CLAIM_HOURS,
    RULE_RESOLVE,
    SEASON_WEEKS,
    SKIPPED,
    TOP_TASKS,
    WAITING,
    Occurrence,
    Person,
    Targets,
    Task,
    WeekScore,
    age_on,
    can_postpone,
    check_person,
    check_task,
    count_done,
    duration_bounds,
    gem_name,
    gems_for,
    is_away,
    is_busy,
    is_due,
    level_for,
    matches_keyword,
    new_stats,
    parse_age_shares,
    pick_assignee,
    planned_points,
    preference_factors,
    round_half_up,
    rule_fires,
    rule_holds,
    score_week,
    share_for_age,
    streak,
    targets_for,
    targets_from_full,
    week_record,
    weekday_list,
    weighted_points,
    window_for,
)

_LOGGER = logging.getLogger(__name__)

PERSON_FIELDS = {
    "id",
    "name",
    "child",
    "color",
    "person_entity",
    "share",
    "calendars",
    "buffer",
    "load_calendar",
    "load_keywords",
    "load_share",
    "prefs",
    "birthday",
    "share_offset",
    "show_points",
}
TASK_FIELDS = {
    "id",
    "name",
    "rhythm",
    "duration",
    "category",
    "weekdays",
    "week_parity",
    "time_of_day",
    "eligible",
    "default_assignee",
    "max_postpone_days",
    "area",
    "trigger_hint",
    "icon",
    "start",
    "then",
    "then_wait",
    "deadline_days",
    "day_calendar",
    "own_duty",
    "point_weight",
    "thanks",
    "skip_calendar",
    "months",
    "rules",
    "active",
}

# So viele Tage voraus liest die Integration die Kalender für „nur an Tagen mit Termin“
DAY_CALENDAR_AHEAD = 14


# Felder eines Termins, die das Vorziehen ändert und Rückgängig wiederherstellt
PULL_SNAPSHOT = ("due", "prev_due", "assignee", "manual", "pulled_from", "pull_prev")

# Was die Karte vom Stand einer Person bekommt
BOARD_STANDING = (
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
)


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def uid_todo(entry_id: str, person_id: str | None) -> str:
    return f"{entry_id}_todo_{person_id or FAMILY_LIST}"


def uid_points(entry_id: str, person_id: str) -> str:
    return f"{entry_id}_points_{person_id}"


def uid_trigger(entry_id: str, task_id: str) -> str:
    return f"{entry_id}_trigger_{task_id}"


class HausmanagerError(Exception):
    """Fehler bei einer Aktion, z. B. unbekannte Aufgabe. Die Meldung ist für Menschen."""


class HausmanagerManager:
    """Hält alle Daten und benachrichtigt Entitäten bei Änderungen."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store[dict] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.persons: dict[str, Person] = {}
        self.tasks: dict[str, Task] = {}
        self.occurrences: dict[str, Occurrence] = {}
        # Wochen und Saison: ab wann gezählt wird, letzte abgeschlossene Woche, Saison, Wochenplan
        self.tracking_start: str = ""
        self.closed_week: str = ""
        self.season = 1
        self.season_week = 0  # abgeschlossene Wochen der laufenden Saison
        self.plan: dict[str, Any] = {}
        # Familienstern: Sterne der Saison und insgesamt, wer als Nächstes ein Erlebnis
        # aussucht, und wie die letzte abgeschlossene Woche ausging
        self.family_stars = 0
        self.family_stars_total = 0
        self.family_turn: str | None = None
        self.family_last: dict[str, Any] = {}
        self._listeners: list[Callable[[], None]] = []
        self._entity_signature: tuple = ()
        self._reload_unsub: CALLBACK_TYPE | None = None
        self._wake_unsub: CALLBACK_TYPE | None = None  # nächste Folgeaufgabe, deren Wartezeit abläuft
        # Zuteilungen nacheinander, weil dazwischen Kalender gelesen werden
        self._assign_lock = asyncio.Lock()
        # Für „nur an Tagen mit Termin“: Tage mit Termin je Kalender, gelesene Kalender und Zeitraum
        self._calendar_days: dict[str, set[str]] = {}
        self._calendar_read: set[str] = set()
        self._calendar_range: tuple[date, date] | None = None
        # Haushalt ausgesetzt: von Hand von bis (ISO), dazu Tage, an denen die Entität es angezeigt hat
        self.household: dict[str, Any] = {}
        self.generated_day = ""  # letzter Tag, für den generate die Termine angelegt hat
        self.away_days: list[str] = []
        # Regeln von außen: beobachtete Entitäten und Zeitgeber für „seit N Minuten“
        self._rule_entities: set[str] = set()
        self._rule_unsub: CALLBACK_TYPE | None = None
        self._rule_timers: dict[tuple[str, int], CALLBACK_TYPE] = {}

    # ---------------------------------------------------------------- Speicher

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.persons = {p["id"]: Person.from_dict(p) for p in data.get("persons", [])}
        self.tasks = {t["id"]: Task.from_dict(t) for t in data.get("tasks", [])}
        self.occurrences = {o["id"]: Occurrence.from_dict(o) for o in data.get("occurrences", [])}
        # Verlauf: Erledigtes, das nicht mehr als Termin gespeichert ist, in knapper Form
        self.archive: list[dict[str, Any]] = [dict(r) for r in data.get("archive") or [] if isinstance(r, dict)]
        self._fill_last_generated()
        score = data.get("score") or {}
        today = self.today()
        # Daten aus 0.1/0.2: gezählt wird ab heute, die laufende Woche ist die erste der ersten Saison
        self.tracking_start = score.get("tracking_start") or today.isoformat()
        self.closed_week = score.get("closed_week") or (monday_of(today) - timedelta(days=7)).isoformat()
        self.season = int(score.get("season") or 1)
        self.season_week = int(score.get("season_week") or 0)
        self.plan = dict(score.get("plan") or {})
        family = data.get("family") or {}
        self.family_stars = int(family.get("stars") or 0)
        self.family_stars_total = int(family.get("stars_total") or 0)
        self.family_turn = family.get("turn")
        self.family_last = dict(family.get("last") or {})
        household = data.get("household") or {}
        self.household = {"from": household.get("from"), "until": household.get("until")}
        self.away_days = sorted(str(d) for d in household.get("days") or [])
        today_iso = today.isoformat()
        self.generated_day = data.get("generated") or (
            today_iso if any(t.last_generated == today_iso for t in self.tasks.values()) else ""
        )
        self._backfill_stats()
        self._entity_signature = self.entity_signature()

    def _fill_last_generated(self) -> None:
        """Daten aus 0.1/0.2: der späteste Termin einer Aufgabe gilt als zuletzt erzeugt."""
        for task in self.tasks.values():
            if task.last_generated is None:
                dues = [o.due for o in self.occurrences.values() if o.task_id == task.id]
                task.last_generated = max(dues) if dues else None

    def _backfill_stats(self) -> None:
        """Daten bis 0.9: Profilzähler einmalig aus den gespeicherten Terminen seit Zählbeginn."""
        for person in self.persons.values():
            if person.stats:
                continue
            stats = new_stats()
            for occ in self.occurrences.values():
                if occ.status != DONE or occ.done_by != person.id or (occ.done_at or "")[:10] < self.tracking_start:
                    continue
                occ.on_time = self._on_time(occ)
                stats = count_done(stats, occ.task_id, occ.on_time)
            person.stats = stats

    def _on_time(self, occ: Occurrence) -> bool:
        """Erledigt bis zum Ende der Zeit dafür (Fälligkeit plus „Zeit dafür“)."""
        task = self.tasks.get(occ.task_id)
        last = date.fromisoformat(occ.due) + timedelta(days=task.deadline_days if task else 0)
        return (occ.done_at or "")[:10] <= last.isoformat()

    async def async_save(self) -> None:
        await self._store.async_save(self.export())

    def export(self) -> dict[str, Any]:
        return {
            "persons": [p.as_dict() for p in self.persons.values()],
            "tasks": [t.as_dict() for t in self.tasks.values()],
            "occurrences": [o.as_dict() for o in self.occurrences.values()],
            "score": {
                "tracking_start": self.tracking_start,
                "closed_week": self.closed_week,
                "season": self.season,
                "season_week": self.season_week,
                "plan": self.plan,
            },
            # Eigener Abschnitt: ältere Versionen lesen ihn nicht und kommen trotzdem mit den Daten zurecht
            "family": {
                "stars": self.family_stars,
                "stars_total": self.family_stars_total,
                "turn": self.family_turn,
                "last": self.family_last,
            },
            "household": {**self.household, "days": self.away_days},
            "generated": self.generated_day,
            "archive": self.archive,
        }

    @callback
    def async_shutdown(self) -> None:
        if self._reload_unsub:
            self._reload_unsub()
            self._reload_unsub = None
        if self._wake_unsub:
            self._wake_unsub()
            self._wake_unsub = None
        if self._rule_unsub:
            self._rule_unsub()
            self._rule_unsub = None
        self._rule_entities = set()
        for unsub in self._rule_timers.values():
            unsub()
        self._rule_timers.clear()

    # --------------------------------------------------- Entitäten und Zuhörer

    def entity_signature(self) -> tuple:
        """Alles, wovon abhängt, welche Entitäten es gibt und wie sie heißen."""
        persons = tuple(sorted((p.id, p.name) for p in self.persons.values()))
        buttons = tuple(sorted((t.id, t.name) for t in self.tasks.values() if t.rhythm == ON_DEMAND and t.active))
        return persons, buttons

    def expected_unique_ids(self) -> set[str]:
        entry_id = self.entry.entry_id
        ids = {uid_todo(entry_id, None)}
        for person in self.persons.values():
            ids.add(uid_todo(entry_id, person.id))
            ids.add(uid_points(entry_id, person.id))
        for task in self.tasks.values():
            if task.rhythm == ON_DEMAND and task.active:
                ids.add(uid_trigger(entry_id, task.id))
        return ids

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
        async_dispatcher_send(self.hass, SIGNAL_BOARD)

    async def _commit(self) -> None:
        await self.async_save()
        self._schedule_wake()
        self._notify()
        if self.entity_signature() != self._entity_signature:
            self._schedule_reload()

    @callback
    def _schedule_reload(self) -> None:
        """Entitäten neu aufbauen, kurz verzögert, damit Serien von Änderungen nur einmal neu laden."""
        if self._reload_unsub:
            self._reload_unsub()
        self._reload_unsub = async_call_later(self.hass, RELOAD_DELAY, self._reload)

    @callback
    def _reload(self, _now: Any) -> None:
        self._reload_unsub = None
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

    # ------------------------------------------------------------------ Abfrage

    @staticmethod
    def today() -> date:
        return dt_util.now().date()

    @staticmethod
    def now_iso() -> str:
        """Zeitpunkt in der Zeitzone von Home Assistant, passend zu today()."""
        return dt_util.now().isoformat(timespec="seconds")

    def due_on(self, task: Task, day: date) -> bool:
        """Ob an `day` ein Termin entsteht: Rhythmus und, falls gewählt, ein Termin im Kalender an dem Tag.

        Weiß die Integration nichts über den Tag (Kalender nicht lesbar oder zu weit voraus), gilt er.
        """
        if not is_due(task, day):
            return False
        return self._allowed_on(task, day) and (
            not task.day_calendar or self._calendar_has(task.day_calendar, day) is not False
        )

    def _allowed_on(self, task: Task, day: date) -> bool:
        """Was eine Aufgabe an `day` aussetzt, unabhängig vom Rhythmus.

        Haushalt ausgesetzt, ein Termin im Kalender für freie Tage, außerhalb der Monate,
        vor „erstmals fällig ab“, oder alle, die infrage kommen, sind ausgesetzt.
        """
        if self.household_off(day):
            return False
        if task.start is not None and day.isoformat() < task.start:
            return False
        if task.months and day.month not in task.months:
            return False
        if task.skip_calendar and self._calendar_has(task.skip_calendar, day) is True:
            return False
        candidates = self._candidates(task)
        return not (candidates and all(self.person_away(p, day) for p in candidates))

    def _calendar_has(self, calendar_id: str, day: date) -> bool | None:
        """Ob der Kalender an `day` einen Termin hat; None: weiß die Integration nicht (gilt dann nicht)."""
        days = self._calendar_days.get(calendar_id)
        rng = self._calendar_range
        if days is None or rng is None or not rng[0] <= day <= rng[1]:
            return None
        return day.isoformat() in days

    def _day_calendars(self) -> set[str]:
        """Kalender, deren Tage die Aufgaben brauchen: nur an Tagen mit Termin, nicht an Tagen mit Termin."""
        return {c for t in self.tasks.values() for c in (t.day_calendar, t.skip_calendar) if c}

    def _calendars_stale(self, day: date) -> bool:
        wanted = self._day_calendars()
        rng = self._calendar_range
        return bool(wanted - self._calendar_read) or (bool(wanted) and (rng is None or not rng[0] <= day <= rng[1]))

    async def async_refresh_day_calendars(self, day: date | None = None) -> None:
        """Die Tage mit Termin aus den Kalendern lesen, die Aufgaben für „nur an Tagen mit Termin“ nutzen."""
        day = day or self.today()
        wanted = self._day_calendars()
        first, last = monday_of(day), day + timedelta(days=DAY_CALENDAR_AHEAD)
        self._calendar_days, self._calendar_read, self._calendar_range = {}, set(wanted), (first, last)
        if not wanted:
            return
        tz = dt_util.get_default_time_zone()
        start = datetime.combine(first, time(), tz)
        end = datetime.combine(last + timedelta(days=1), time(), tz)
        events = await self._async_calendar_events(wanted, start, end)
        for entity_id, items in events.items():
            found: set[str] = set()
            for ev_start, ev_end, _, _ in _spans(items, tz):
                begin = ev_start.astimezone(tz).date()
                # Das Ende gehört nicht mehr dazu, bei ganztägigen Terminen ist es der Folgetag
                end_day = (ev_end - timedelta(microseconds=1)).astimezone(tz).date() if ev_end > ev_start else begin
                current = max(begin, first)
                while current <= min(end_day, last):
                    found.add(current.isoformat())
                    current += timedelta(days=1)
            self._calendar_days[entity_id] = found

    def items_for(self, assignee: str | None) -> list[Occurrence]:
        """Offene Termine bis heute plus heute Erledigtes für eine Liste.

        Die Familienliste zeigt nur Offenes: Was dort jemand abhakt, wandert zu dieser Person.
        """
        today = self.today().isoformat()
        result = []
        for occ in self.occurrences.values():
            if occ.assignee != assignee or occ.task_id not in self.tasks:
                continue
            if occ.status == OPEN and occ.due <= today:
                result.append(occ)
            elif occ.status == DONE and (occ.done_at or "")[:10] == today and (assignee or self.claimable(occ)):
                result.append(occ)
        return sorted(result, key=lambda o: (o.status != OPEN, o.due, self.tasks[o.task_id].name))

    def board(self) -> dict[str, Any]:
        """Anzeigedaten für die Dashboard-Karte.

        Enthält nur, was die Karte zeigt: nie Anteile, Kalender, Puffer oder Stichworte.
        """
        today = self.today()
        persons = []
        for person in self.persons.values():
            standing = self.standing(person.id)
            persons.append(
                {
                    "id": person.id,
                    "name": person.name,
                    "child": person.child,
                    "color": person.color,
                    "points": person.points,
                    "show_points": person.show_points,
                    "away": self.person_away(person.id, today),
                    "away_until": person.away_until if self.person_away(person.id, today) else None,
                    **{key: standing[key] for key in BOARD_STANDING},
                }
            )
        items = [self._board_item(occ, today) for lane in (None, *self.persons) for occ in self.items_for(lane)]
        chained = self.chained()
        on_demand = sorted(
            (
                {
                    "task_id": task.id,
                    "name": task.name,
                    "category": task.category,
                    "icon": task.icon,
                    "duration": task.duration,
                    "points": self.task_points(task),
                }
                for task in self.tasks.values()
                # Folgeaufgaben kommen von selbst, dafür gibt es keine Kachel
                if task.rhythm == ON_DEMAND and task.active and task.id not in chained
            ),
            key=lambda t: t["name"].casefold(),
        )
        waiting = sorted(
            (self._waiting_item(occ) for occ in self.occurrences.values() if occ.status == WAITING),
            key=lambda w: (w["ready_at"] is None, w["ready_at"] or "", w["name"].casefold()),
        )
        upcoming = []
        for offset in range(1, PREVIEW_DAYS + 1):
            day = today + timedelta(days=offset)
            upcoming.append(
                {"date": day.isoformat(), "tasks": [self._preview_item(task, occ) for task, occ in self.upcoming(day)]}
            )
        return {
            "loaded": True,
            "auto_assign": self.auto_assign,
            "family": self.family(),
            "today": today.isoformat(),
            "season": self.season,
            "season_week": min(self.season_week + 1, SEASON_WEEKS),
            "season_weeks": SEASON_WEEKS,
            "persons": persons,
            "items": items,
            "upcoming": upcoming,
            "on_demand": on_demand,
            "waiting": waiting,
            # Für die Punkte-Regeln: ob es eigene Pflichten gibt (welche, steht nicht drin)
            "own_duties": any(task.own_duty and task.active for task in self.tasks.values()),
            # Nur ob die Alterstabelle gilt, nie Geburtstage oder Anteile
            "age_rule": any(p.child and p.birthday for p in self.persons.values()),
            # Haushalt ausgesetzt (z. B. Urlaub): heute keine neuen Termine
            "household_away": self.household_off(today),
            "household_until": self.household.get("until") if self.household_off(today) else None,
        }

    def _board_item(self, occ: Occurrence, today: date) -> dict[str, Any]:
        task = self.tasks[occ.task_id]
        until = date.fromisoformat(max(occ.due, occ.pulled_from or occ.due)) + timedelta(days=task.deadline_days)
        return {
            "id": occ.id,
            "task_id": task.id,
            "name": task.name,
            "category": task.category,
            "icon": task.icon,
            **self._duration_item(task, occ),
            "time_of_day": task.time_of_day,
            "due": occ.due,
            # Vorgezogenes ist erst ab seinem eigentlichen Tag überfällig, mit „Zeit dafür“ erst danach
            "late": max(0, (today - until).days),
            "until": until.isoformat() if task.deadline_days else None,
            "status": occ.status,
            "assignee": occ.assignee,
            "done_by": occ.done_by,
            "done_at": occ.done_at,
            "earned": occ.points,
            "from_family": occ.from_family,
            "manual": occ.manual,
            "postponed": occ.postponed,
            "can_postpone": can_postpone(task, occ, 1),
            "max_postpone_days": task.max_postpone_days,
            "pulled_from": occ.pulled_from,
            "reason": occ.reason,
            "resolved": occ.resolved_at is not None,
            # Hat sich von selbst erledigt: bis dahin kann man noch sagen, wer es war
            "claim_until": self._claim_until(occ).isoformat(timespec="seconds") if self.claimable(occ) else None,
        }

    def _duration_item(self, task: Task, occ: Occurrence) -> dict[str, Any]:
        """Zeitaufwand und Punkte eines Termins, dazu was sich daran korrigieren lässt."""
        low, high = duration_bounds(task.duration)
        return {
            "duration": self.minutes_of(occ),
            "points": self.occurrence_points(task, occ),
            "base_duration": task.duration,
            "duration_min": low,
            "duration_max": high,
            "can_adjust": self.can_adjust(occ),
        }

    def _waiting_item(self, occ: Occurrence) -> dict[str, Any]:
        task = self.tasks[occ.task_id]
        before = self.occurrences.get(occ.after) if occ.after else None
        return {
            "id": occ.id,
            "task_id": task.id,
            "name": task.name,
            "category": task.category,
            "icon": task.icon,
            "duration": task.duration,
            "points": self.task_points(task),
            "ready_at": occ.ready_at,
            "after": self.tasks[before.task_id].name if before and before.task_id in self.tasks else None,
            "candidates": self._candidates(task),
        }

    def _preview_item(self, task: Task, occ: Occurrence | None) -> dict[str, Any]:
        return {
            "task_id": task.id,
            "name": task.name,
            "category": task.category,
            "icon": task.icon,
            "duration": task.duration,
            "points": self.task_points(task),
            "time_of_day": task.time_of_day,
            # Feste Zuständigkeit; was die Automatik verteilt, steht erst am Tag selbst fest
            "assignee": occ.assignee if occ else self._initial_assignee(task),
            "occurrence_id": occ.id if occ else None,
            "postponed": occ is not None,
            "daily": task.rhythm == DAILY,
            "pullable": occ is not None or task.rhythm != DAILY,
            "candidates": self._candidates(task),
        }

    def upcoming(self, day: date) -> list[tuple[Task, Occurrence | None]]:
        """Was an einem kommenden Tag voraussichtlich ansteht.

        Neue Termine nach Rhythmus, dazu Termine, die auf diesen Tag aufgeschoben
        sind (mit Termin). Was bis dahin offen bleibt, steht weiter heute an und
        fehlt hier. Monatliche und längere Aufgaben erscheinen nur am ersten Tag.
        """
        today = self.today()
        if day <= today:
            return []
        iso = day.isoformat()
        open_occ: dict[str, Occurrence] = {}
        pulled: set[str] = set()
        for occ in self.occurrences.values():
            if occ.status == OPEN:
                open_occ.setdefault(occ.task_id, occ)
            elif occ.pulled_from == iso:
                pulled.add(occ.task_id)
        result: list[tuple[Task, Occurrence | None]] = []
        for task in self.tasks.values():
            if (occ := open_occ.get(task.id)) is not None:
                if occ.due == iso:
                    result.append((task, occ))
                continue
            if task.id in pulled or not self.due_on(task, day):
                continue
            between = (today + timedelta(days=n) for n in range(1, (day - today).days))
            if task.rhythm != DAILY and any(self.due_on(task, earlier) for earlier in between):
                continue
            result.append((task, None))
        return result

    def week_points(self, person_id: str, monday: date | None = None) -> int:
        """Punkte einer Person in der Woche ab `monday` (ohne Angabe: diese Woche)."""
        monday = monday or monday_of(self.today())
        first = max(monday.isoformat(), self.tracking_start)
        last = (monday + timedelta(days=6)).isoformat()
        return sum(
            o.points
            for o in self.occurrences.values()
            if o.status == DONE and o.done_by == person_id and first <= (o.done_at or "")[:10] <= last
        )

    def get_occurrence(self, occ_id: str) -> Occurrence:
        try:
            return self.occurrences[occ_id]
        except KeyError as err:
            raise HausmanagerError(f"Unbekannter Termin: {occ_id}") from err

    def get_task(self, task_id: str) -> Task:
        try:
            return self.tasks[task_id]
        except KeyError as err:
            raise HausmanagerError(f"Unbekannte Aufgabe: {task_id}") from err

    def _check_person(self, person_id: str | None) -> None:
        if person_id is not None and person_id not in self.persons:
            raise HausmanagerError(f"Unbekannte Person: {person_id}")

    def _done_today(self, task_id: str, iso: str) -> bool:
        """Ob die Aufgabe heute schon erledigt oder übersprungen wurde."""
        return any(
            o.task_id == task_id and o.status != OPEN and (o.due == iso or (o.done_at or "")[:10] == iso)
            for o in self.occurrences.values()
        )

    def _has_open(self, task_id: str) -> bool:
        return any(o.task_id == task_id and o.status == OPEN for o in self.occurrences.values())

    def _candidates(self, task: Task) -> list[str]:
        """Wer für die Aufgabe infrage kommt (leere Auswahl: alle), feste Zuständigkeit eingeschlossen."""
        return [p for p in self.persons if not task.eligible or p in task.eligible or p == task.default_assignee]

    def chained(self) -> set[str]:
        """Aufgaben, die Folgeaufgabe einer anderen sind."""
        return {t for task in self.tasks.values() for t in task.then}

    def _first_assignee(self, task: Task, day: date | None = None) -> str | None:
        """Wie _initial_assignee, aber ohne ausgesetzte Personen: deren Arbeit geht an die anderen."""
        person = self._initial_assignee(task)
        if person is not None and self.person_away(person, day or self.today()):
            return None
        return person

    @staticmethod
    def _initial_assignee(task: Task) -> str | None:
        """Feste Zuständigkeit, oder die einzige Person, die infrage kommt."""
        if task.default_assignee:
            return task.default_assignee
        if len(task.eligible) == 1:
            return task.eligible[0]
        return None

    # --------------------------------------------------------------- Personen

    def _upsert_person(self, data: dict[str, Any]) -> tuple[Person, bool]:
        data = {k: v for k, v in data.items() if k in PERSON_FIELDS}
        if "birthday" in data:
            birthday = data["birthday"]
            data["birthday"] = birthday.isoformat() if isinstance(birthday, date) else (birthday or None)
        person_id = data.pop("id", None) or (slugify(data["name"]) if data.get("name") else None)
        if not person_id:
            raise HausmanagerError("Name oder ID der Person fehlt")
        if person_id == FAMILY_LIST:
            raise HausmanagerError(f"Die ID „{FAMILY_LIST}“ ist für die Familienliste reserviert")
        existing = self.persons.get(person_id)
        if existing is None and not data.get("name"):
            raise HausmanagerError("Für eine neue Person fehlt der Name")
        person = replace(existing, **data) if existing else Person(id=person_id, **data)
        try:
            check_person(person)
        except ValueError as err:
            raise HausmanagerError(str(err)) from err
        self.persons[person_id] = person
        return person, existing is None

    async def async_set_person(self, data: dict[str, Any]) -> tuple[Person, bool]:
        """Person anlegen oder ändern. Gibt (Person, neu angelegt) zurück."""
        result = self._upsert_person(data)
        await self._commit()
        return result

    async def async_remove_person(self, person_id: str) -> None:
        if person_id not in self.persons:
            raise HausmanagerError(f"Unbekannte Person: {person_id}")
        del self.persons[person_id]
        for occ in self.occurrences.values():
            if occ.assignee == person_id and occ.status == OPEN:
                occ.assignee = None
                occ.manual = False
        for task in self.tasks.values():
            if person_id in task.eligible:
                task.eligible = [p for p in task.eligible if p != person_id]
            if task.default_assignee == person_id:
                task.default_assignee = None
        await self._commit()

    # --------------------------------------------------------------- Aufgaben

    def _upsert_task(self, data: dict[str, Any], check_then: bool = True) -> tuple[Task, bool]:
        # Bis Version 0.8 gab es nur einen Wochentag: „weekday“ gilt weiter, wenn „weekdays“ fehlt
        if "weekday" in data and "weekdays" not in data:
            data = {**data, "weekdays": data["weekday"]}
        data = {k: v for k, v in data.items() if k in TASK_FIELDS}
        if "weekdays" in data:
            try:
                data["weekdays"] = weekday_list(data["weekdays"])
            except ValueError as err:
                raise HausmanagerError(str(err)) from err
        for key in ("day_calendar", "skip_calendar"):
            if key in data:
                data[key] = data[key] or None
        if "months" in data:
            data["months"] = sorted(set(data["months"] or []))
        if "rules" in data:
            data["rules"] = [dict(rule) for rule in data["rules"] or []]
        if "thanks" in data:
            data["thanks"] = (data["thanks"] or "").strip() or None
        if "eligible" in data:
            data["eligible"] = list(dict.fromkeys(data["eligible"] or []))
        if "start" in data:
            start = data["start"]
            data["start"] = start.isoformat() if isinstance(start, date) else (start or None)
        if "icon" in data:
            data["icon"] = (data["icon"] or "").strip() or None
        if "then" in data:
            data["then"] = list(dict.fromkeys(data["then"] or []))
        task_id = data.pop("id", None) or (slugify(data["name"]) if data.get("name") else None)
        if not task_id:
            raise HausmanagerError("Name oder ID der Aufgabe fehlt")
        existing = self.tasks.get(task_id)
        if existing is None:
            missing = [key for key in ("name", "rhythm", "duration") if data.get(key) in (None, "")]
            if missing:
                raise HausmanagerError("Für eine neue Aufgabe fehlen: " + ", ".join(missing))
        task = replace(existing, **data) if existing else Task(id=task_id, **data)
        try:
            check_task(task)
        except ValueError as err:
            raise HausmanagerError(str(err)) from err
        unknown = [p for p in (*task.eligible, task.default_assignee) if p and p not in self.persons]
        if unknown:
            raise HausmanagerError("Unbekannte Person: " + ", ".join(unknown))
        self.tasks[task_id] = task
        if check_then:
            try:
                self._check_then()
            except HausmanagerError:
                if existing is None:
                    del self.tasks[task_id]
                else:
                    self.tasks[task_id] = existing
                raise
        return task, existing is None

    def _check_then(self) -> None:
        """Folgeaufgaben müssen es geben."""
        unknown = sorted({t for task in self.tasks.values() for t in task.then if t not in self.tasks})
        if unknown:
            raise HausmanagerError("Unbekannte Folgeaufgabe: " + ", ".join(unknown))

    async def async_set_task(self, data: dict[str, Any]) -> tuple[Task, bool]:
        """Aufgabe anlegen oder ändern. Gibt (Aufgabe, neu angelegt) zurück."""
        result = self._upsert_task(data)
        if self._calendars_stale(self.today()):
            await self.async_refresh_day_calendars()
        created = self._sync_today([result[0].id])
        await self._commit()
        self.async_setup_rules()
        if created and self.auto_assign:
            await self.async_auto_assign()
        return result

    async def async_create_task(self, data: dict[str, Any]) -> Task:
        """Neue Aufgabe anlegen. Die ID entsteht aus dem Namen; eine vorhandene wird nie überschrieben."""
        name = str(data.get("name") or "").strip()
        task_id = slugify(name) if name else ""
        if not task_id:
            raise HausmanagerError("Die Aufgabe braucht einen Namen")
        if task_id in self.tasks:
            raise HausmanagerError(f"Eine Aufgabe mit dem Namen „{name}“ gibt es schon")
        task, _ = await self.async_set_task({**data, "name": name, "id": task_id})
        return task

    async def async_remove_task(self, task_id: str) -> None:
        """Aufgabe löschen. Offene und wartende Termine fallen weg, Erledigtes bleibt für die Wochenpunkte."""
        self.get_task(task_id)
        del self.tasks[task_id]
        for occ_id in [o.id for o in self.occurrences.values() if o.task_id == task_id and o.status != DONE]:
            del self.occurrences[occ_id]
        for person in self.persons.values():
            person.prefs.pop(task_id, None)
        for task in self.tasks.values():
            if task_id in task.then:
                task.then = [t for t in task.then if t != task_id]
        await self._commit()
        self.async_setup_rules()

    async def async_import(self, persons: list[dict], tasks: list[dict]) -> dict[str, int]:
        """Mehrere Personen und Aufgaben auf einmal anlegen oder ändern. Alles oder nichts."""
        snapshot = (dict(self.persons), dict(self.tasks))
        counts = {"persons_created": 0, "persons_updated": 0, "tasks_created": 0, "tasks_updated": 0}
        changed: list[str] = []
        try:
            for data in persons:
                _, created = self._upsert_person(data)
                counts["persons_created" if created else "persons_updated"] += 1
            for data in tasks:
                task, created = self._upsert_task(data, check_then=False)
                changed.append(task.id)
                counts["tasks_created" if created else "tasks_updated"] += 1
            # Erst am Ende: Folgeaufgaben dürfen auch weiter hinten im Import stehen
            self._check_then()
        except HausmanagerError:
            self.persons, self.tasks = snapshot
            raise
        if self._calendars_stale(self.today()):
            await self.async_refresh_day_calendars()
        created = self._sync_today(changed)
        await self._commit()
        self.async_setup_rules()
        if created and self.auto_assign:
            await self.async_auto_assign()
        return counts

    def catalog(self) -> dict[str, Any]:
        """Für die Pflege-Ansicht der Karte: alle Aufgaben mit ihren Einstellungen.

        Personen nur mit Name und Farbe: nie Anteile, Kalender, Puffer, Stichworte oder Vorlieben.
        Von den Kalendern, die Aufgaben für „nur an Tagen mit Termin“ nutzen, nur die Tage mit Termin.
        """
        after: dict[str, list[str]] = {}
        for task in self.tasks.values():
            for follow in task.then:
                after.setdefault(follow, []).append(task.id)
        counts: dict[tuple[str, str], int] = {}
        for occ in self.occurrences.values():
            counts[(occ.task_id, occ.status)] = counts.get((occ.task_id, occ.status), 0) + 1
        tasks = [
            {
                **{key: getattr(task, key) for key in TASK_FIELDS},
                "points": self.task_points(task),
                "last_done": task.last_done,
                "after": sorted(after.get(task.id, [])),
                "open": counts.get((task.id, OPEN), 0),
                "waiting": counts.get((task.id, WAITING), 0),
            }
            for task in sorted(self.tasks.values(), key=lambda t: (t.category.casefold(), t.name.casefold()))
        ]
        areas = sorted(
            ({"id": area.id, "name": area.name} for area in ar.async_get(self.hass).async_list_areas()),
            key=lambda a: a["name"].casefold(),
        )
        rng = self._calendar_range
        used = sorted(self._day_calendars())
        calendars = [
            {
                "id": entity_id,
                "name": state.name if (state := self.hass.states.get(entity_id)) else entity_id,
                # Nur die Tage mit Termin, nie die Termine selbst
                "days": sorted(self._calendar_days[entity_id]) if entity_id in self._calendar_days else None,
            }
            for entity_id in used
        ]
        return {
            "loaded": True,
            "today": self.today().isoformat(),
            "tasks": tasks,
            "calendars": calendars,
            "calendar_range": [rng[0].isoformat(), rng[1].isoformat()] if rng else None,
            "persons": [
                {"id": p.id, "name": p.name, "color": p.color, "child": p.child} for p in self.persons.values()
            ],
            "areas": areas,
        }

    # ------------------------------------------------------------------ Profile

    def profiles(self) -> dict[str, Any]:
        """Für das Profil auf der Karte: Stand, Verlauf der Saison und Zähler je Person.

        Wie die Anzeigedaten für alle Benutzer: nie Anteile, Kalender, Puffer, Stichworte oder einzelne Vorlieben.
        """
        persons = []
        for person in self.persons.values():
            standing = self.standing(person.id)
            history = [week for week in person.history if week.get("season") == self.season]
            stats = {**new_stats(), **person.stats}
            top = sorted(
                ((task_id, n) for task_id, n in stats["tasks"].items() if task_id in self.tasks and n > 0),
                key=lambda x: (-x[1], self.tasks[x[0]].name.casefold()),
            )[:TOP_TASKS]
            rateable = {task.id for task in self.rateable(person.id)}
            state = self.hass.states.get(person.person_entity) if person.person_entity else None
            persons.append(
                {
                    "id": person.id,
                    "name": person.name,
                    "color": person.color,
                    "child": person.child,
                    "person_entity": person.person_entity,
                    "picture": state.attributes.get("entity_picture") if state else None,
                    "points": person.points,
                    "show_points": person.show_points,
                    **standing,
                    "history": [
                        {key: week.get(key) for key in ("week", "points", "goal", "full", "reached", "stars")}
                        for week in history
                    ],
                    "streak": streak(person.history),
                    "done": stats["done"],
                    "on_time": stats["on_time"],
                    "helped": stats["helped"],
                    "done_total": stats["done_total"],
                    "top": [
                        {"task_id": tid, "name": self.tasks[tid].name, "icon": self.tasks[tid].icon, "count": n}
                        for tid, n in top
                    ],
                    "prefs_rated": len(rateable & set(person.prefs)),
                    "prefs_total": len(rateable),
                }
            )
        return {
            "loaded": True,
            "today": self.today().isoformat(),
            "week": monday_of(self.today()).isoformat(),
            "season": self.season,
            "season_week": min(self.season_week + 1, SEASON_WEEKS),
            "season_weeks": SEASON_WEEKS,
            "persons": persons,
        }

    async def async_update_profile(
        self,
        person_id: str,
        name: str | None = None,
        color: str | None = None,
        show_points: bool | None = None,
    ) -> Person:
        """Was jede Person im Profil selbst ändern darf: Anzeigename, Farbe, ob sie Punkte sehen will."""
        self._check_person(person_id)
        data: dict[str, Any] = {"id": person_id}
        if name is not None:
            name = name.strip()
            if not name:
                raise HausmanagerError("Der Name darf nicht leer sein")
            data["name"] = name
        if color is not None:
            data["color"] = color
        if show_points is not None:
            data["show_points"] = bool(show_points)
        person, _ = self._upsert_person(data)
        await self._commit()
        return person

    # --------------------------------------------------------------- Vorlieben

    def rateable(self, person_id: str) -> list[Task]:
        """Aufgaben, die die Automatik dieser Person geben kann: nur dort zählt eine Vorliebe."""
        return [
            task
            for task in self.tasks.values()
            if self._initial_assignee(task) is None and person_id in self._candidates(task)
        ]

    def preferences(self) -> list[dict[str, Any]]:
        """Für die Bewertungsrunde der Karte: pro Person die Aufgaben mit ihrer Vorliebe (None = offen)."""
        result = []
        for person in self.persons.values():
            tasks = sorted(self.rateable(person.id), key=lambda t: (t.category.casefold(), t.name.casefold()))
            result.append(
                {
                    "id": person.id,
                    "name": person.name,
                    "color": person.color,
                    "tasks": [
                        {
                            "task_id": task.id,
                            "name": task.name,
                            "category": task.category,
                            "icon": task.icon,
                            "duration": task.duration,
                            "active": task.active,
                            "preference": person.prefs.get(task.id),
                        }
                        for task in tasks
                    ],
                }
            )
        return result

    async def async_set_preference(self, person_id: str, task_id: str, preference: str | None) -> None:
        """Vorliebe setzen (like, neutral, dislike); None nimmt die Bewertung zurück."""
        if not person_id:
            raise HausmanagerError("Die Person fehlt")
        self._check_person(person_id)
        task = self.get_task(task_id)
        person = self.persons[person_id]
        if preference is not None and preference not in PREFERENCES:
            raise HausmanagerError("Die Vorliebe muss like, neutral oder dislike sein")
        if task not in self.rateable(person_id):
            raise HausmanagerError(
                f"{person.name} bekommt „{task.name}“ nie automatisch, eine Vorliebe ändert daran nichts"
            )
        if preference is None:
            person.prefs.pop(task_id, None)
        else:
            person.prefs[task_id] = preference
        await self._commit()

    def _preference_factor(self, person_id: str, task: Task) -> float:
        person = self.persons[person_id]
        if not person.prefs:
            return 1.0
        return preference_factors(person.prefs, (t.id for t in self.rateable(person_id))).get(task.id, 1.0)

    # ------------------------------------------------------------------ Termine

    async def async_generate(self, day: date | None = None) -> int:
        """Fällige Termine für `day` anlegen.

        Pro Aufgabe höchstens ein offener Termin und höchstens einer pro Tag:
        Wer heute schon abgehakt hat, bekommt nach einem Neustart keinen neuen.
        """
        day = day or self.today()
        await self.async_refresh_day_calendars(day)
        self._close_weeks(day)
        if day == self.today():
            self.generated_day = day.isoformat()
            if self._household_state_away():
                self._mark_away(day)
        created = 0
        pulled = {o.task_id for o in self.occurrences.values() if o.pulled_from == day.isoformat()}
        for task in self.tasks.values():
            if not self.due_on(task, day) or task.last_generated == day.isoformat():
                continue
            task.last_generated = day.isoformat()
            # Schon vorgezogen: der Termin für heute ist schon erledigt oder steht noch an
            if task.id not in pulled and not self._has_open(task.id):
                occ = Occurrence(task_id=task.id, due=day.isoformat(), assignee=self._first_assignee(task, day))
                self.occurrences[occ.id] = occ
                created += 1
        self._prune(day)
        await self.async_update_plan(day)
        await self._commit()
        if self.auto_assign:
            await self.async_auto_assign(day)
        return created

    def _sync_today(self, task_ids: list[str]) -> int:
        """Nach einer Änderung an Aufgaben die Termine von heute nachziehen. Gibt die Zahl neuer Termine zurück.

        Ist eine Aufgabe heute nicht mehr fällig (anderer Tag, andere Woche, pausiert), fällt ihr
        heute entstandener Termin weg, solange niemand ihn angefasst hat. Ist sie neu fällig, entsteht
        er gleich. Erst wenn die Termine für heute schon angelegt sind, sonst übernimmt das generate.
        """
        today = self.today()
        iso = today.isoformat()
        if self.generated_day != iso:
            return 0
        pulled = {o.task_id for o in self.occurrences.values() if o.pulled_from == iso}
        created = 0
        for task_id in dict.fromkeys(task_ids):
            task = self.tasks.get(task_id)
            if task is None:
                continue
            due = self.due_on(task, today)
            if task.last_generated == iso and not due:
                untouched = [
                    o.id
                    for o in self.occurrences.values()
                    if o.task_id == task.id
                    and o.status == OPEN
                    and o.due == iso
                    and not o.manual
                    and not o.postponed
                    and o.prev_due is None
                    and o.pulled_from is None
                    and o.pull_prev is None
                    and o.after is None
                ]
                for occ_id in untouched:
                    del self.occurrences[occ_id]
                if not any(o.task_id == task.id and o.due == iso for o in self.occurrences.values()):
                    task.last_generated = None
            elif task.last_generated != iso and due:
                task.last_generated = iso
                if task.id not in pulled and not self._has_open(task.id) and not self._done_today(task.id, iso):
                    occ = Occurrence(task_id=task.id, due=iso, assignee=self._first_assignee(task, today))
                    self.occurrences[occ.id] = occ
                    created += 1
        return created

    def _prune(self, day: date) -> None:
        """Erledigte Termine nach einiger Zeit aus dem Speicher entfernen."""
        cutoff = (day - timedelta(days=KEEP_DONE_DAYS)).isoformat()
        stale = [o.id for o in self.occurrences.values() if o.status != OPEN and (o.done_at or o.due)[:10] < cutoff]
        known = {r.get("id") for r in self.archive}
        for occ_id in stale:
            occ = self.occurrences.pop(occ_id)
            # Für den Verlauf bleibt ein knapper Eintrag
            if occ.status in (DONE, SKIPPED) and occ.done_at and occ.id not in known:
                self.archive.append(self._record(occ))
        keep = (day - timedelta(days=ARCHIVE_DAYS)).isoformat()
        self.archive = [r for r in self.archive if (r.get("done_at") or "")[:10] >= keep]

    # ------------------------------------------------------------------ Verlauf

    def _record(self, occ: Occurrence) -> dict[str, Any]:
        """Ein Eintrag im Verlauf: was, wer, wann, wie lange. Namen so, wie sie damals hießen."""
        task = self.tasks.get(occ.task_id)
        base = task.duration if task else occ.duration or 0
        late = 0
        if occ.status == DONE and occ.on_time is False and occ.done_at:
            until = date.fromisoformat(occ.due) + timedelta(days=task.deadline_days if task else 0)
            late = max(0, (date.fromisoformat(occ.done_at[:10]) - until).days)
        person = self.persons.get(occ.done_by) if occ.done_by else None
        return {
            "id": occ.id,
            "task_id": occ.task_id,
            "name": task.name if task else occ.task_id,
            "icon": task.icon if task else None,
            "category": task.category if task else None,
            "status": occ.status,
            "due": occ.due,
            "done_at": occ.done_at,
            "done_by": occ.done_by,
            "done_by_name": person.name if person else None,
            "minutes": occ.duration if occ.duration is not None else base,
            "base": base,
            "points": occ.points,
            "on_time": occ.on_time,
            "late": late,
            "from_family": occ.from_family,
            # Für jemand anderen übernommen (nicht von der Familienliste)
            "helped_for": occ.assignee if occ.done_by and occ.assignee not in (None, occ.done_by) else None,
            "resolved": occ.resolved_at is not None,
            "duration_at": occ.duration_at if occ.duration is not None else None,
            "duration_user": occ.duration_user if occ.duration is not None else None,
        }

    def _user_persons(self) -> dict[str, str]:
        """Benutzer in Home Assistant → Person im Hausmanager, über die verknüpfte person-Entität."""
        result = {}
        for person in self.persons.values():
            state = self.hass.states.get(person.person_entity) if person.person_entity else None
            if state and (user_id := state.attributes.get("user_id")):
                result[user_id] = person.id
        return result

    def history(self, first: date, last: date) -> list[dict[str, Any]]:
        """Erledigtes und Übersprungenes von `first` bis `last` (einschließlich), das Neueste zuerst.

        Für alle Benutzer: wer, was, wann, wie lange. Statt der Benutzer-ID steht dort,
        welche Person den Zeitaufwand angepasst hat (falls bekannt).
        """
        lo, hi = first.isoformat(), last.isoformat()
        records = {r["id"]: r for r in self.archive if lo <= (r.get("done_at") or "")[:10] <= hi}
        for occ in self.occurrences.values():
            if occ.status in (DONE, SKIPPED) and occ.done_at and lo <= occ.done_at[:10] <= hi:
                records[occ.id] = self._record(occ)
        users = self._user_persons()
        entries = []
        for record in records.values():
            entry = {k: v for k, v in record.items() if k != "duration_user"}
            entry["duration_by"] = users.get(record.get("duration_user") or "")
            entries.append(entry)
        return sorted(entries, key=lambda e: e.get("done_at") or "", reverse=True)

    async def async_trigger(self, task_id: str, person_id: str | None = None) -> Occurrence:
        """Eine Aufgabe (typisch „bei Bedarf“) für heute auslösen. Nie doppelt offen.

        Wartet die Aufgabe als Folgeaufgabe, wird sie stattdessen jetzt fällig.
        """
        task = self.get_task(task_id)
        self._check_person(person_id)
        waiting = sorted(
            (o for o in self.occurrences.values() if o.task_id == task.id and o.status == WAITING),
            key=lambda o: (o.ready_at or "~", o.due),
        )
        if waiting:
            occ = waiting[0]
            await self._async_open(occ, person_id)
            await self._commit()
            self._fire_released([occ])
            return occ
        for occ in self.occurrences.values():
            if occ.task_id == task.id and occ.status == OPEN:
                return occ
        occ = Occurrence(task_id=task.id, due=self.today().isoformat())
        # Sofort eintragen, damit ein zweiter Druck auf den Knopf keinen zweiten Termin anlegt
        self.occurrences[occ.id] = occ
        await self._async_open(occ, person_id)
        await self._commit()
        return occ

    async def _async_open(self, occ: Occurrence, person_id: str | None = None) -> None:
        """Termin ab jetzt fällig machen und zuteilen: Person, feste Zuständigkeit oder Automatik."""
        task = self.tasks[occ.task_id]
        occ.status = OPEN
        occ.due = self.today().isoformat()
        occ.ready_at = None
        occ.assignee = person_id if person_id is not None else self._first_assignee(task)
        occ.manual = person_id is not None
        if occ.assignee is None and self.auto_assign and self.persons:
            async with self._assign_lock:
                # Frei sein muss man in den nächsten Stunden
                now = dt_util.now()
                window = (now, now + ON_DEMAND_WINDOW)
                busy, shares = await self._async_assign_context(now.date(), *window)
                if self._assignable(occ):
                    occ.assignee = self._choose(task, self._week_loads(now.date()), shares, busy, window)

    # ------------------------------------------------------------- Aussetzen

    def household_rule(self) -> tuple[str, str] | None:
        """Entität und Zustand, solange der Haushalt ausgesetzt ist (Einstellung unter „Konfigurieren“)."""
        entity = self.entry.options.get(CONF_HOUSEHOLD_ENTITY)
        state = str(self.entry.options.get(CONF_HOUSEHOLD_STATE) or "").strip()
        return (entity, state) if entity and state else None

    def _household_state_away(self) -> bool:
        rule = self.household_rule()
        if rule is None:
            return False
        current = self.hass.states.get(rule[0])
        return current is not None and current.state == rule[1]

    def household_off(self, day: date) -> bool:
        """Ob der Haushalt an `day` ausgesetzt ist: von Hand oder weil die Entität es an dem Tag angezeigt hat."""
        if day.isoformat() in self.away_days:
            return True
        return is_away(self.household.get("from"), self.household.get("until"), day)

    def person_away(self, person_id: str | None, day: date) -> bool:
        person = self.persons.get(person_id) if person_id else None
        return person is not None and is_away(person.away_from, person.away_until, day)

    def _mark_away(self, day: date) -> None:
        if day.isoformat() not in self.away_days:
            self.away_days = sorted([*self.away_days, day.isoformat()])[-AWAY_DAYS_KEEP:]

    async def async_suspend(
        self, task_id: str | None = None, person_id: str | None = None, until: date | None = None
    ) -> None:
        """Aussetzen ab heute bis einschließlich `until` (ohne: bis auf Weiteres): eine Aufgabe, eine Person oder alles.

        Aufgabe: ohne Enddatum pausiert, mit Enddatum „erstmals fällig ab“ dem Tag danach.
        Person: bekommt nichts zugeteilt, ihre eigenen Pflichten ruhen, ihr Offenes geht an die anderen.
        Die Ziele bleiben, wie sie sind. Haushalt: keine neuen Termine, die Tage zählen nicht zum Wochenziel.
        """
        today = self.today()
        if task_id and person_id:
            raise HausmanagerError("Entweder eine Aufgabe oder eine Person, nicht beides")
        if until is not None and until < today:
            raise HausmanagerError("Das Enddatum liegt in der Vergangenheit")
        if task_id:
            task = self.get_task(task_id)
            if until is None:
                task.active = False
            else:
                task.start = (until + timedelta(days=1)).isoformat()
            self._sync_today([task.id])
        elif person_id:
            self._check_person(person_id)
            person = self.persons[person_id]
            person.away_from = today.isoformat()
            person.away_until = until.isoformat() if until else None
            for occ in self.occurrences.values():
                task = self.tasks.get(occ.task_id)
                if occ.status != OPEN or occ.assignee != person_id or task is None or self._owner(task):
                    continue
                if any(p != person_id for p in self._candidates(task)):
                    occ.assignee, occ.manual = None, False
            self._sync_today(list(self.tasks))
        else:
            self.household = {"from": today.isoformat(), "until": until.isoformat() if until else None}
            self._sync_today(list(self.tasks))
        await self._commit()
        if self.auto_assign:
            await self.async_auto_assign()

    async def async_resume(self, task_id: str | None = None, person_id: str | None = None) -> None:
        """Aussetzen beenden. Was heute fällig ist, entsteht gleich."""
        today = self.today()
        if task_id and person_id:
            raise HausmanagerError("Entweder eine Aufgabe oder eine Person, nicht beides")
        if task_id:
            task = self.get_task(task_id)
            task.active = True
            if task.start is not None and task.start > today.isoformat():
                task.start = None
            self._sync_today([task.id])
        elif person_id:
            self._check_person(person_id)
            person = self.persons[person_id]
            person.away_from = person.away_until = None
            self._sync_today(list(self.tasks))
        else:
            self.household = {}
            self.away_days = [d for d in self.away_days if d != today.isoformat()]
            await self.async_generate()
            return
        await self._commit()
        if self.auto_assign:
            await self.async_auto_assign()

    # --------------------------------------------------------- Regeln von außen

    @callback
    def async_setup_rules(self) -> None:
        """Die Entitäten beobachten, die Regeln an Aufgaben und das Aussetzen des Haushalts brauchen."""
        entities = {rule["entity"] for task in self.tasks.values() for rule in task.rules}
        if household := self.household_rule():
            entities.add(household[0])
        if entities == self._rule_entities:
            return
        if self._rule_unsub:
            self._rule_unsub()
            self._rule_unsub = None
        self._rule_entities = entities
        if entities:
            self._rule_unsub = async_track_state_change_event(self.hass, sorted(entities), self._state_changed)

    @callback
    def _state_changed(self, event: Any) -> None:
        data = event.data
        old, new = data.get("old_state"), data.get("new_state")
        self.hass.async_create_task(
            self._async_state_changed(data["entity_id"], old.state if old else None, new.state if new else None)
        )

    async def _async_state_changed(self, entity_id: str, old: str | None, new: str | None) -> None:
        household = self.household_rule()
        if household and entity_id == household[0] and old != new:
            await self._async_household_changed(old == household[1], new == household[1])
        for task in list(self.tasks.values()):
            for index, rule in enumerate(task.rules):
                if rule["entity"] != entity_id:
                    continue
                key = (task.id, index)
                if rule_holds(rule, new) is not True:
                    self._cancel_rule_timer(key)
                    continue
                if not rule_fires(rule, old, new):
                    continue
                self._cancel_rule_timer(key)
                if rule["for_minutes"]:
                    self._rule_timers[key] = async_call_later(
                        self.hass,
                        timedelta(minutes=rule["for_minutes"]),
                        self._rule_timer_factory(task.id, index, dict(rule)),
                    )
                else:
                    await self.async_apply_rule(task.id, rule)

    def _rule_timer_factory(self, task_id: str, index: int, rule: dict) -> Callable[[datetime], None]:
        @callback
        def _done(_now: datetime) -> None:
            self._rule_timers.pop((task_id, index), None)
            task = self.tasks.get(task_id)
            if task is None or index >= len(task.rules) or task.rules[index] != rule:
                return
            current = self.hass.states.get(rule["entity"])
            if rule_holds(rule, current.state if current else None) is True:
                self.hass.async_create_task(self.async_apply_rule(task_id, rule))

        return _done

    def _cancel_rule_timer(self, key: tuple[str, int]) -> None:
        if unsub := self._rule_timers.pop(key, None):
            unsub()

    async def _async_household_changed(self, was_away: bool, is_away_now: bool) -> None:
        """Die Entität für den Haushalt hat gewechselt: ab jetzt ausgesetzt, oder wieder da."""
        today = self.today()
        if is_away_now and not was_away:
            self._mark_away(today)
            self._sync_today(list(self.tasks))
            await self._commit()
        elif was_away and not is_away_now and today.isoformat() in self.away_days:
            self.away_days = [d for d in self.away_days if d != today.isoformat()]
            await self.async_generate()

    async def async_apply_rule(self, task_id: str, rule: dict) -> None:
        """Wirkung einer Regel: setzen (Termin entsteht oder Wartendes wird frei) oder auflösen."""
        task = self.tasks.get(task_id)
        if task is None or not task.active:
            return
        if rule["effect"] == RULE_RESOLVE:
            for occ in [o for o in self.occurrences.values() if o.task_id == task.id and o.status == OPEN]:
                await self.async_resolve(occ.id)
            return
        if not self._allowed_on(task, self.today()):
            return
        if task.id in self.chained():
            # Folgeschritt: nur freigeben, was gerade wartet
            await self.async_release(task_ids=[task.id])
            return
        if self._has_open(task.id):
            return
        occ = await self.async_trigger(task.id)
        if rule.get("label") and occ.status == OPEN and occ.reason is None:
            occ.reason = rule["label"]
            await self._commit()

    def _claim_until(self, occ: Occurrence) -> datetime:
        return _parse(occ.resolved_at or occ.done_at or self.now_iso()) + timedelta(hours=RESOLVE_CLAIM_HOURS)

    def claimable(self, occ: Occurrence) -> bool:
        """Von selbst erledigt, noch ohne Person, und noch nicht zu lange her."""
        return (
            occ.resolved_at is not None
            and occ.status == DONE
            and occ.done_by is None
            and dt_util.now() <= self._claim_until(occ)
        )

    async def async_resolve(self, occ_id: str) -> None:
        """Offenen Termin auflösen, weil der Bedarf weg ist: erledigt, ohne Person und Punkte.

        Wer es war, kann es danach noch sagen (claim) und bekommt dann die Punkte.
        """
        occ = self.get_occurrence(occ_id)
        if occ.status != OPEN:
            raise HausmanagerError("Nur offene Termine können sich erledigen")
        task = self.get_task(occ.task_id)
        occ.status = DONE
        occ.done_by = None
        occ.done_at = occ.resolved_at = self.now_iso()
        occ.points = 0
        occ.prev_last_done = task.last_done
        task.last_done = self.today().isoformat()
        follow_ups = await self._async_start_follow_ups(task, occ)
        await self._commit()
        self.hass.bus.async_fire(
            EVENT_TASK_RESOLVED,
            {
                "occurrence_id": occ.id,
                "task_id": task.id,
                "task": task.name,
                "assignee": occ.assignee,
                "claim_until": self._claim_until(occ).isoformat(timespec="seconds"),
            },
        )
        self._fire_released([f for f in follow_ups if f.status == OPEN])

    async def async_claim(self, occ_id: str, person_id: str) -> dict[str, Any]:
        """„Wer war's?“: einen aufgelösten Termin nachträglich einer Person gutschreiben."""
        occ = self.get_occurrence(occ_id)
        self._check_person(person_id)
        if not person_id:
            raise HausmanagerError("Wer war es?")
        if occ.resolved_at is None or occ.status != DONE or occ.done_by is not None:
            raise HausmanagerError("Nur Termine, die sich von selbst erledigt haben, lassen sich nachträglich zuordnen")
        if not self.claimable(occ):
            raise HausmanagerError(f"Das geht nur bis {RESOLVE_CLAIM_HOURS} Stunden danach")
        task = self.get_task(occ.task_id)
        occ.status = OPEN
        task.last_done = occ.prev_last_done
        return await self.async_complete(occ.id, person_id, follow_ups=False, done_at=occ.resolved_at)

    # ---------------------------------------------------------- Folgeaufgaben

    async def _async_start_follow_ups(self, task: Task, done: Occurrence) -> list[Occurrence]:
        """Folgeaufgaben eines erledigten Termins anlegen: sofort fällig oder wartend."""
        created = []
        now = dt_util.now()
        for task_id in task.then:
            follow = self.tasks.get(task_id)
            if follow is None or not follow.active:
                continue
            occ = Occurrence(task_id=follow.id, due=now.date().isoformat(), status=WAITING, after=done.id)
            if task.then_wait:
                occ.ready_at = (now + timedelta(minutes=task.then_wait)).isoformat(timespec="seconds")
            self.occurrences[occ.id] = occ
            if task.then_wait == 0:
                await self._async_open(occ)
            created.append(occ)
        return created

    async def async_release(
        self, occ_id: str | None = None, task_ids: list[str] | None = None, person_id: str | None = None
    ) -> list[Occurrence]:
        """Wartende Folgeaufgaben jetzt fällig machen: einen Termin oder alle wartenden dieser Aufgaben.

        Wartet nichts, passiert nichts. So kann z. B. das Ende eines Geräts mehrere
        mögliche Folgeaufgaben nennen, fällig wird nur, was gerade wartet.
        """
        self._check_person(person_id)
        if occ_id is None and not task_ids:
            raise HausmanagerError("Termin oder Aufgabe fehlt")
        for task_id in task_ids or []:
            self.get_task(task_id)
        if occ_id is not None:
            occ = self.get_occurrence(occ_id)
            if occ.status != WAITING:
                raise HausmanagerError("Nur wartende Folgeaufgaben können freigegeben werden")
            chosen = [occ]
        else:
            chosen = [o for o in self.occurrences.values() if o.status == WAITING and o.task_id in task_ids]
        chosen = [o for o in chosen if o.task_id in self.tasks]
        for occ in chosen:
            await self._async_open(occ, person_id)
        if chosen:
            await self._commit()
            self._fire_released(chosen)
        return chosen

    async def async_release_due(self) -> list[Occurrence]:
        """Folgeaufgaben, deren Wartezeit abgelaufen ist, fällig machen."""
        now = dt_util.now()
        due = [
            o
            for o in self.occurrences.values()
            if o.status == WAITING and o.ready_at and o.task_id in self.tasks and _parse(o.ready_at) <= now
        ]
        for occ in sorted(due, key=lambda o: o.ready_at or ""):
            await self._async_open(occ)
        if due:
            await self._commit()
            self._fire_released(due)
        return due

    def _fire_released(self, occs: list[Occurrence]) -> None:
        for occ in occs:
            task = self.tasks.get(occ.task_id)
            self.hass.bus.async_fire(
                EVENT_TASK_RELEASED,
                {
                    "occurrence_id": occ.id,
                    "task_id": occ.task_id,
                    "task": task.name if task else None,
                    "person": occ.assignee,
                },
            )

    @callback
    def _schedule_wake(self) -> None:
        """Zeitgeber auf die nächste Folgeaufgabe stellen, deren Wartezeit abläuft."""
        if self._wake_unsub:
            self._wake_unsub()
            self._wake_unsub = None
        times = [_parse(o.ready_at) for o in self.occurrences.values() if o.status == WAITING and o.ready_at]
        if times:
            when = max(min(times), dt_util.now() + timedelta(seconds=1))
            self._wake_unsub = async_track_point_in_time(self.hass, self._async_wake, when)

    async def _async_wake(self, _now: datetime) -> None:
        self._wake_unsub = None
        await self.async_release_due()
        self._schedule_wake()

    async def async_pull(self, task_id: str, day: date | None = None, person_id: str | None = None) -> Occurrence:
        """Eine Aufgabe, die an `day` ansteht, auf heute vorziehen. An `day` kommt sie dann nicht noch einmal.

        Ohne `day` der nächste Tag (bis eine Woche voraus), an dem sie ansteht.
        Ohne Person bekommt sie die feste Zuständigkeit oder die Familienliste.
        """
        task = self.get_task(task_id)
        self._check_person(person_id)
        today = self.today()
        last = today + timedelta(days=PULL_MAX_DAYS)
        if day is not None and not today < day <= last:
            raise HausmanagerError(f"Vorziehen geht von morgen bis {PULL_MAX_DAYS} Tage voraus")
        days = [day] if day else [today + timedelta(days=n) for n in range(1, PULL_MAX_DAYS + 1)]
        found = next(
            ((d, occ) for d in days for t, occ in self.upcoming(d) if t.id == task.id),
            None,
        )
        if found is None:
            when = f"am {day.strftime('%d.%m.')}" if day else "in den nächsten Tagen"
            raise HausmanagerError(f"„{task.name}“ steht {when} nicht an")
        found_day, occ = found
        if occ is None:
            if task.rhythm == DAILY:
                raise HausmanagerError(f"„{task.name}“ kommt jeden Tag und lässt sich nicht vorziehen")
            occ = Occurrence(
                task_id=task.id,
                due=today.isoformat(),
                assignee=person_id if person_id is not None else self._initial_assignee(task),
                manual=person_id is not None,
                pulled_from=found_day.isoformat(),
            )
            self.occurrences[occ.id] = occ
        else:
            # Aufgeschoben auf diesen Tag: den Termin zurückholen, Rückgängig stellt alles wieder her
            occ.pull_prev = {key: getattr(occ, key) for key in PULL_SNAPSHOT}
            occ.due = today.isoformat()
            occ.prev_due = None
            occ.pulled_from = found_day.isoformat()
            if person_id is not None:
                occ.assignee = person_id
                occ.manual = True
        await self._commit()
        return occ

    async def async_complete(
        self, occ_id: str, person_id: str | None = None, *, follow_ups: bool = True, done_at: str | None = None
    ) -> dict[str, Any]:
        """Termin abhaken, Punkte gutschreiben, Effekte als Event melden und zurückgeben.

        `follow_ups=False` und `done_at`: nur für „Wer war's?“ nach dem Auflösen,
        das die Folgeaufgaben schon gestartet hat.
        """
        occ = self.get_occurrence(occ_id)
        if occ.status == DONE:
            return {"occurrence_id": occ.id, "task_id": occ.task_id, "already_done": True}
        if occ.status != OPEN:
            raise HausmanagerError("Nur offene Termine können abgehakt werden")
        task = self.get_task(occ.task_id)
        person_id = person_id or occ.assignee
        self._check_person(person_id)
        own = person_id is not None and occ.assignee == person_id
        # Für jemand anderen übernommen (nicht von der Familienliste)
        helped_for = occ.assignee if person_id and occ.assignee not in (None, person_id) else None
        before = self.score(person_id) if person_id else None

        occ.status = DONE
        occ.done_by = person_id
        occ.done_at = done_at or self.now_iso()
        occ.points = self.occurrence_points(task, occ) if person_id else 0
        occ.prev_last_done = task.last_done
        task.last_done = self.today().isoformat()
        if occ.assignee is None and person_id:
            # Von der Familienliste aus erledigt: wandert mit den Punkten zur Person
            occ.assignee = person_id
            occ.from_family = True
        if person_id:
            occ.on_time = self._on_time(occ)
            person = self.persons[person_id]
            person.stats = count_done(person.stats, task.id, occ.on_time, helped=helped_for is not None)

        event: dict[str, Any] = {
            "occurrence_id": occ.id,
            "task_id": task.id,
            "task": task.name,
            "person": person_id,
            "points": occ.points,
            "from_family": occ.from_family,
            "helped_for": helped_for,
            "thanks": task.thanks,
            "fireworks": False,
            "gems": [],
        }
        follow_ups = await self._async_start_follow_ups(task, occ) if follow_ups else []
        event["follow_ups"] = [
            {
                "occurrence_id": f.id,
                "task_id": f.task_id,
                "name": self.tasks[f.task_id].name,
                "status": f.status,
                "ready_at": f.ready_at,
                "assignee": f.assignee,
            }
            for f in follow_ups
        ]
        if person_id and before is not None:
            person = self.persons[person_id]
            person.points += occ.points
            after = self.score(person_id)
            stars_before, stars_after = person.season_stars + before.stars, person.season_stars + after.stars
            total_before, total_after = person.stars + before.stars, person.stars + after.stars
            reached = after.reached and not before.reached
            bonus_star = after.bonus > before.bonus
            day_done = own and not any(o.status == OPEN for o in self.items_for(person_id))
            event.update(
                total=person.points,
                week_points=after.points,
                goal=after.goal,
                full=after.full,
                capped=after.capped,
                was_capped=before.capped,
                gained=after.stars - before.stars,
                reached=reached,
                bonus_star=bonus_star,
                bonus_pot=after.pot,
                stars=stars_after,
                level=level_for(total_after),
                level_up=level_for(total_after) > level_for(total_before),
                gems=[gem_name(n) for n in range(gems_for(stars_before) + 1, gems_for(stars_after) + 1)],
                day_done=day_done,
                fireworks=reached or bonus_star or day_done,
            )
        await self._commit()
        self.hass.bus.async_fire(EVENT_TASK_COMPLETED, event)
        self._fire_released([f for f in follow_ups if f.status == OPEN])
        return event

    async def async_undo(self, occ_id: str) -> None:
        """Rückgängig: Abhaken samt Punkten, Überspringen, das letzte Aufschieben oder das Vorziehen."""
        occ = self.get_occurrence(occ_id)
        if occ.status == SKIPPED:
            await self._undo_skip(occ)
            return
        if occ.status == OPEN:
            if occ.prev_due is not None and occ.postponed > 0:
                occ.due = occ.prev_due
                occ.prev_due = None
                occ.postponed -= 1
                await self._commit()
            elif occ.pulled_from is not None and occ.pulled_from > self.today().isoformat():
                # Ist der Tag schon da, steht die Aufgabe ohnehin an
                await self._undo_pull(occ)
            return
        if occ.task_id not in self.tasks:
            raise HausmanagerError("Die Aufgabe gibt es nicht mehr, das Abhaken bleibt")
        person = self.persons.get(occ.done_by) if occ.done_by else None
        if person:
            person.points = max(0, person.points - occ.points)
            helped = occ.assignee not in (None, occ.done_by) and not occ.from_family
            person.stats = count_done(person.stats, occ.task_id, bool(occ.on_time), -1, helped=helped)
        occ.on_time = None
        if occ.from_family:
            occ.assignee = None
            occ.from_family = False
        task = self.tasks.get(occ.task_id)
        if task and task.last_done == (occ.done_at or "")[:10]:
            # Sonst gälte z. B. eine monatliche Aufgabe nach dem Zurücknehmen als erledigt
            task.last_done = occ.prev_last_done
        occ.status = OPEN
        occ.done_by = None
        occ.done_at = None
        occ.points = 0
        # Folgeaufgaben, die daraus entstanden und noch nicht erledigt sind, fallen weg
        for follow_id in [o.id for o in self.occurrences.values() if o.after == occ.id and o.status in (OPEN, WAITING)]:
            del self.occurrences[follow_id]
        await self._commit()
        self.hass.bus.async_fire(EVENT_TASK_UNDONE, {"occurrence_id": occ.id, "task_id": occ.task_id})

    async def _undo_pull(self, occ: Occurrence) -> None:
        """Vorgezogenes zurück an seinen Tag: neu Entstandenes verschwindet, Aufgeschobenes wird wie vorher."""
        if occ.pull_prev is None:
            del self.occurrences[occ.id]
        else:
            prev = occ.pull_prev
            for key in PULL_SNAPSHOT:
                setattr(occ, key, prev.get(key))
            occ.manual = bool(occ.manual)
        await self._commit()

    async def _undo_skip(self, occ: Occurrence) -> None:
        task = self.tasks.get(occ.task_id)
        if task and task.last_done == (occ.done_at or "")[:10]:
            task.last_done = occ.prev_last_done
        occ.status = OPEN
        occ.done_at = None
        await self._commit()

    # ------------------------------------------------ Zeitaufwand eines Termins

    def minutes_of(self, occ: Occurrence) -> int:
        """Zeitaufwand eines Termins: korrigiert oder aus dem Katalog."""
        if occ.duration is not None:
            return occ.duration
        task = self.tasks.get(occ.task_id)
        return task.duration if task else 0

    def occurrence_points(self, task: Task, occ: Occurrence) -> int:
        """Punkte für einen Termin, nach seinem Zeitaufwand."""
        return weighted_points(task, occ.duration)

    def can_adjust(self, occ: Occurrence) -> bool:
        """Offen, oder in dieser Woche erledigt: abgeschlossene Wochen bleiben, wie sie sind."""
        if occ.status == OPEN:
            return True
        return occ.status == DONE and (occ.done_at or "")[:10] >= monday_of(self.today()).isoformat()

    async def async_set_duration(self, occ_id: str, minutes: int | None, user_id: str | None = None) -> dict[str, Any]:
        """Zeitaufwand nur für diesen Termin setzen (None: zurück auf den Katalogwert).

        Höchstens 30 Minuten weniger oder mehr als im Katalog, nie unter 5 Minuten. Ist der Termin
        schon erledigt, ändern sich seine Punkte mit; das geht nur in der laufenden Woche.
        """
        occ = self.get_occurrence(occ_id)
        task = self.get_task(occ.task_id)
        if not self.can_adjust(occ):
            raise HausmanagerError(
                "Den Zeitaufwand gibt es nur für offene oder in dieser Woche erledigte Termine zu ändern"
            )
        low, high = duration_bounds(task.duration)
        if minutes is not None and not low <= minutes <= high:
            raise HausmanagerError(f"„{task.name}“ geht für einen Termin nur mit {low} bis {high} Minuten")
        if minutes == task.duration:
            minutes = None
        result: dict[str, Any] = {"occurrence_id": occ.id, "task_id": task.id}
        if minutes == occ.duration:
            return {**result, "duration": self.minutes_of(occ), "points": occ.points, "delta": 0}
        person_id = occ.done_by if occ.status == DONE else None
        before = self.score(person_id) if person_id else None
        occ.duration = minutes
        occ.duration_at = self.now_iso()
        occ.duration_user = user_id
        delta = 0
        if person_id and person_id in self.persons:
            points = self.occurrence_points(task, occ)
            delta = points - occ.points
            occ.points = points
            person = self.persons[person_id]
            person.points = max(0, person.points + delta)
        result.update(duration=self.minutes_of(occ), points=self.occurrence_points(task, occ), delta=delta)
        if before is not None and person_id in self.persons:
            after = self.score(person_id)
            result.update(
                person=person_id,
                week_points=after.points,
                goal=after.goal,
                reached=after.reached and not before.reached,
                gained=after.stars - before.stars,
            )
        await self._commit()
        return result

    async def async_postpone(self, occ_id: str, days: int) -> None:
        occ = self.get_occurrence(occ_id)
        task = self.get_task(occ.task_id)
        if not can_postpone(task, occ, days):
            raise HausmanagerError(f"„{task.name}“ kann höchstens {task.max_postpone_days} Tage aufgeschoben werden")
        occ.prev_due = occ.due
        occ.postponed += days
        occ.due = (max(date.fromisoformat(occ.due), self.today()) + timedelta(days=days)).isoformat()
        await self._commit()

    async def async_skip(self, occ_id: str) -> None:
        occ = self.get_occurrence(occ_id)
        if occ.status != OPEN:
            raise HausmanagerError("Nur offene Termine können übersprungen werden")
        occ.status = SKIPPED
        occ.done_at = self.now_iso()
        if task := self.tasks.get(occ.task_id):
            occ.prev_last_done = task.last_done
            # Zählt für den Rhythmus wie erledigt, sonst käme eine monatliche Aufgabe am nächsten Tag wieder
            task.last_done = self.today().isoformat()
        await self._commit()

    async def async_assign(self, occ_id: str, person_id: str | None, manual: bool = True) -> None:
        """Von Hand zuteilen (None = Familienliste). Die Automatik ändert das danach nicht mehr.

        `manual=False` stellt eine automatische Zuteilung wieder her, z. B. beim Rückgängig auf der Karte.
        """
        self._check_person(person_id)
        occ = self.get_occurrence(occ_id)
        if occ.status != OPEN:
            raise HausmanagerError("Nur offene Termine können zugeteilt werden")
        occ.assignee = person_id
        occ.manual = manual
        await self._commit()

    # -------------------------------------------------- Wochenziel und Saison

    def _plan_window(self, monday: date) -> tuple[date, date]:
        """Tage der Woche, die zählen: ab Montag, in der ersten Woche erst ab Beginn der Zählung."""
        first = max(monday, date.fromisoformat(self.tracking_start)) if self.tracking_start else monday
        return first, monday + timedelta(days=6)

    @staticmethod
    def _owner(task: Task) -> str | None:
        """Wessen eigene Pflicht die Aufgabe ist; None: gemeinsame Hausarbeit."""
        return task.default_assignee if task.own_duty else None

    def _week_total(self, monday: date, since: date | None = None, owner: str | None = None) -> int:
        """Punkte der Wochenarbeit: fester Rhythmus nach Plan, „bei Bedarf“ nach Durchschnitt.

        Ohne `owner` die gemeinsame Hausarbeit, mit `owner` nur die eigenen Pflichten dieser Person.
        """
        first, last = self._plan_window(monday)
        if since is not None:
            first = max(first, since)
        if first > last:
            return 0
        days = sum(1 for i in range((last - first).days + 1) if not self.household_off(first + timedelta(days=i)))
        tasks = [task for task in self.tasks.values() if self._owner(task) == owner]
        planned = planned_points(tasks, first, last, self.due_on, self.task_points)
        return planned + round_half_up(self._on_demand_rate(first, owner) * days)

    def _on_demand_rate(self, before: date, owner: str | None = None) -> float:
        """Punkte pro Tag aus aktiven Aufgaben „bei Bedarf“ in den Tagen vor `before` (gemeinsam oder von `owner`)."""
        dues = [o.due for o in self.occurrences.values()]
        if not dues:
            return 0.0
        start = max(before - timedelta(days=PLAN_HISTORY_DAYS), date.fromisoformat(min(dues)))
        days = (before - start).days
        if days <= 0:
            return 0.0
        first, last = start.isoformat(), (before - timedelta(days=1)).isoformat()
        points = sum(
            self.task_points(self.tasks[o.task_id])
            for o in self.occurrences.values()
            if o.task_id in self.tasks
            and self.tasks[o.task_id].rhythm == ON_DEMAND
            and self.tasks[o.task_id].active
            and self._owner(self.tasks[o.task_id]) == owner
            and o.status not in (SKIPPED, WAITING)
            and first <= o.due <= last
        )
        return points / max(days, PLAN_MIN_DAYS)

    async def async_update_plan(self, day: date | None = None) -> None:
        """Ziele der Woche einmal festlegen, damit sie sich unter der Woche nicht ändern.

        Nur eine Woche ohne Arbeit (z. B. noch keine Aufgaben) wird neu gerechnet, dann ab `day`.
        """
        day = day or self.today()
        monday = monday_of(day)
        planned = self.plan.get("week") == monday.isoformat() and bool(self.plan.get("total"))
        if planned and self.plan.get("rules", 1) == PLAN_RULES:
            return
        first, last = self._plan_window(monday)
        # Ein Plan nach älteren Regeln wird für die ganze Woche neu gerechnet, ein leerer erst ab heute
        if not planned:
            first = max(first, day)
        total = self._week_total(monday, first)
        shares = await self._async_plan_shares(first, last) if first <= last else {}
        shares_sum = sum(shares.values())
        self.plan = {
            "week": monday.isoformat(),
            "rules": PLAN_RULES,
            "total": total,
            # Damit Tage, an denen der Haushalt später ausgesetzt wird, das Ziel anteilig senken
            "first": first.isoformat(),
            "away": self._away_count(first, last),
            # Nur der Anteil an der gemeinsamen Arbeit; eigene Pflichten rechnet _week_plan laufend dazu
            "targets": {pid: list(astuple(targets_for(total, share, shares_sum))) for pid, share in shares.items()},
        }

    async def _async_plan_shares(self, first: date, last: date) -> dict[str, float]:
        """Durchschnittlicher Anteil jeder Person über die Tage, besondere Tage eingerechnet."""
        tz = dt_util.get_default_time_zone()
        wanted = {p.load_calendar for p in self.persons.values() if p.load_calendar and p.load_keywords}
        start = datetime.combine(first, time(), tz)
        end = datetime.combine(last + timedelta(days=1), time(), tz)
        events = await self._async_calendar_events(wanted, start, end) if wanted else {}
        days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        shares: dict[str, float] = {}
        for person in self.persons.values():
            special = []
            if person.load_calendar and person.load_keywords:
                special = [
                    (ev_start, ev_end)
                    for ev_start, ev_end, _, summary in _spans(events.get(person.load_calendar, []), tz)
                    if matches_keyword(summary, person.load_keywords)
                ]
            daily = []
            for day in days:
                day_start = datetime.combine(day, time(), tz)
                day_end = day_start + timedelta(days=1)
                share = self.share_of(person, day)
                if any(ev_start < day_end and ev_end > day_start for ev_start, ev_end in special):
                    share = share * person.load_share / 100
                daily.append(share)
            shares[person.id] = sum(daily) / len(daily) if daily else self.share_of(person, first)
        return shares

    def _week_plan(self, monday: date) -> tuple[int, dict[str, Targets]]:
        """Wochenarbeit und Ziele aller Personen, aus dem festgelegten Plan oder neu gerechnet."""
        stored: dict[str, Any] = {}
        factor = 1.0
        if self.plan.get("week") == monday.isoformat() and self.plan.get("rules", 1) == PLAN_RULES:
            stored = self.plan.get("targets") or {}
            factor = self._away_factor(monday)
            total = round_half_up(int(self.plan.get("total") or 0) * factor)
        else:
            total = self._week_total(monday)
        shares = {p.id: self.share_of(p, monday) for p in self.persons.values()}
        shares_sum = sum(shares.values())
        targets = {}
        for person in self.persons.values():
            own = self._own_week(monday, person.id)
            if person.id in stored:
                targets[person.id] = targets_from_full(round_half_up(Targets(*stored[person.id]).full * factor) + own)
            else:
                targets[person.id] = targets_for(total, shares[person.id], shares_sum, own)
        return total, targets

    def _away_count(self, first: date, last: date) -> int:
        return sum(1 for i in range((last - first).days + 1) if self.household_off(first + timedelta(days=i)))

    def _away_factor(self, monday: date) -> float:
        """Anteil der Tage im festgelegten Plan, an denen der Haushalt nicht ausgesetzt ist (gegenüber dem Plan)."""
        _, last = self._plan_window(monday)
        try:
            first = date.fromisoformat(self.plan.get("first") or "")
        except ValueError:
            first = self._plan_window(monday)[0]
        days = (last - first).days + 1
        planned = days - int(self.plan.get("away") or 0)
        if days <= 0 or planned <= 0:
            return 1.0
        return max(0, days - self._away_count(first, last)) / planned

    def _own_week(self, monday: date, owner: str) -> int:
        """Punkte der eigenen Pflichten einer Person in der Woche von `monday`.

        Bis heute zählen die Termine, die es tatsächlich gab (ohne Übersprungenes), danach der Plan.
        So zählt eine eigene Pflicht, die unter der Woche dazukommt, erst ab ihrem ersten Tag.
        """
        first, last = self._plan_window(monday)
        tasks = {task.id: task for task in self.tasks.values() if self._owner(task) == owner}
        if first > last or not tasks:
            return 0
        today = self.today()
        lo, hi = first.isoformat(), min(last, today).isoformat()
        total = sum(
            self.task_points(tasks[occ.task_id])
            for occ in self.occurrences.values()
            if occ.task_id in tasks and occ.status not in (SKIPPED, WAITING) and lo <= occ.due <= hi
        )
        # Vorgezogenes kommt an seinem eigentlichen Tag nicht noch einmal
        pulled = {(occ.task_id, occ.pulled_from) for occ in self.occurrences.values() if occ.pulled_from}

        def due(task: Task, day: date) -> bool:
            return (task.id, day.isoformat()) not in pulled and self.due_on(task, day)

        if first <= today <= last:
            # Heute noch nicht angelegt (vor Mitternacht oder gerade neu): nach Plan
            total += sum(
                self.task_points(task)
                for task in tasks.values()
                if task.last_generated != today.isoformat() and due(task, today)
            )
        since = max(first, today + timedelta(days=1))
        if since <= last:
            total += planned_points(tasks.values(), since, last, due, self.task_points)
            total += round_half_up(self._on_demand_rate(since, owner) * ((last - since).days + 1))
        return total

    def score(self, person_id: str, monday: date | None = None) -> WeekScore:
        """Stand einer Person in der Woche ab `monday` (ohne Angabe: diese Woche)."""
        monday = monday or monday_of(self.today())
        _, targets = self._week_plan(monday)
        person = self.persons.get(person_id)
        return score_week(
            self.week_points(person_id, monday),
            targets.get(person_id, NO_TARGETS),
            person.pot if person else 0,
        )

    def standing(self, person_id: str) -> dict[str, Any]:
        """Alles, was eine Anzeige über eine Person braucht: Woche, Bonus, Sterne, Edelsteine, Saison."""
        person = self.persons[person_id]
        score = self.score(person_id)
        stars = person.season_stars + score.stars
        total = person.stars + score.stars
        gems = gems_for(stars)
        return {
            "level": level_for(total),
            "stars": stars,
            "stars_total": total,
            "week_points": score.points,
            "week_goal": score.goal,
            "week_full": score.full,
            "week_reached": score.reached,
            "week_stars": score.stars,
            # Fortschritt zum Wochenziel in Prozent, für die Ringe auf der Karte (kann über 100 gehen)
            "week_percent": round_half_up(score.points * 100 / score.goal) if score.goal > 0 else 0,
            "bonus_pot": score.pot,
            "bonus_cap": score.cap,
            "bonus_capped": score.capped,
            "gems": gems,
            "gem": gem_name(gems),
            "gem_list": [gem_name(n) for n in range(1, gems + 1)],
            "treasure": [gem_name(n) for n in person.treasure if n > 0],
            "season": self.season,
            "season_week": min(self.season_week + 1, SEASON_WEEKS),
            "season_weeks": SEASON_WEEKS,
        }

    def _close_weeks(self, today: date) -> None:
        """Abgelaufene Wochen auswerten: Sterne und Bonustopf gutschreiben, Saison weiterzählen."""
        monday = monday_of(today)
        closed = date.fromisoformat(self.closed_week) if self.closed_week else monday - timedelta(days=7)
        while closed + timedelta(days=7) < monday:
            closed += timedelta(days=7)
            self._close_week(closed)
        self.closed_week = closed.isoformat()

    def _close_week(self, monday: date) -> None:
        total, targets = self._week_plan(monday)
        if total <= 0:
            return  # eine Woche ohne Arbeit, z. B. im Urlaub, zählt nicht
        family_points = family_goal = 0
        for person in self.persons.values():
            person_targets = targets.get(person.id, NO_TARGETS)
            if person_targets.goal <= 0:
                continue
            score = score_week(self.week_points(person.id, monday), person_targets, person.pot)
            person.stars += score.stars
            person.season_stars += score.stars
            person.pot = score.pot
            person.history = [*person.history, week_record(monday, self.season, score)][-HISTORY_WEEKS:]
            family_points += score.points
            family_goal += score.goal
        if self.persons:
            # Alle zusammen haben die Wochenarbeit geschafft: ein Stern für die Familie, ein Kind sucht aus
            reached = family_goal > 0 and family_points >= family_goal
            chooser = self._family_chooser() if reached else None
            if reached:
                self.family_stars += 1
                self.family_stars_total += 1
                self.family_turn = self._family_next(chooser)
            self.family_last = {
                "week": monday.isoformat(),
                "points": family_points,
                "goal": family_goal,
                "reached": reached,
                "chooser": chooser,
            }
        self.season_week += 1
        if self.season_week >= SEASON_WEEKS:
            self._end_season()

    def _end_season(self) -> None:
        """Saison vorbei: Edelsteine in die Schatzkiste, die Reihe beginnt neu. Level und Sterne insgesamt bleiben."""
        for person in self.persons.values():
            person.treasure = [*person.treasure, gems_for(person.season_stars)]
            person.season_stars = 0
            person.pot = 0
            person.stats = new_stats(person.stats.get("done_total", 0))
        self.family_stars = 0
        self.season += 1
        self.season_week = 0

    async def async_new_season(self) -> None:
        """Die laufende Saison jetzt beenden, z. B. für einen Neustart mit neuen Regeln.

        Die laufende Woche gehört schon zur neuen Saison.
        """
        self._end_season()
        await self._commit()

    # ------------------------------------------------- Anteil und Familienstern

    @property
    def age_shares(self) -> tuple[tuple[int, int], ...]:
        try:
            return parse_age_shares(self.entry.options[CONF_AGE_SHARES])
        except (KeyError, ValueError):
            return AGE_SHARES

    @property
    def experiences(self) -> list[str]:
        """Erlebnisse, aus denen beim Familienstern ausgesucht wird (frei, nur in Home Assistant)."""
        return [str(e).strip() for e in self.entry.options.get(CONF_EXPERIENCES) or [] if str(e).strip()]

    @staticmethod
    def task_points(task: Task) -> int:
        """Punkte einer Aufgabe nach ihrem Gewicht."""
        return weighted_points(task)

    def share_of(self, person: Person, day: date) -> float:
        """Anteil an der gemeinsamen Arbeit. Bei Kindern mit Geburtstag nach der Alterstabelle."""
        if person.child and person.birthday:
            try:
                birthday = date.fromisoformat(person.birthday)
            except ValueError:
                return float(person.share)
            share = share_for_age(age_on(birthday, day), self.age_shares) + person.share_offset
            return float(min(100, max(0, share)))
        return float(person.share)

    def _family_order(self) -> list[str]:
        """Wer reihum ein Erlebnis aussucht: die Kinder, ohne Kinder alle."""
        children = [p.id for p in self.persons.values() if p.child]
        return children or list(self.persons)

    def _family_chooser(self) -> str | None:
        order = self._family_order()
        if not order:
            return None
        return self.family_turn if self.family_turn in order else order[0]

    def _family_next(self, chooser: str | None) -> str | None:
        order = self._family_order()
        if not order:
            return None
        if chooser not in order:
            return order[0]
        return order[(order.index(chooser) + 1) % len(order)]

    def family(self) -> dict[str, Any] | None:
        """Familienstern für die Karte: Fortschritt der Woche, Sterne, wer als Nächstes aussucht."""
        if not self.persons:
            return None
        monday = monday_of(self.today())
        _, targets = self._week_plan(monday)
        ids = [pid for pid, t in targets.items() if t.goal > 0 and pid in self.persons]
        goal = sum(targets[pid].goal for pid in ids)
        points = sum(self.week_points(pid, monday) for pid in ids)
        chooser = self._family_chooser()
        last = dict(self.family_last)
        if last.get("chooser") in self.persons:
            last["chooser_name"] = self.persons[last["chooser"]].name
        return {
            "points": points,
            "goal": goal,
            "percent": round_half_up(points * 100 / goal) if goal > 0 else 0,
            "reached": goal > 0 and points >= goal,
            "stars": self.family_stars,
            "stars_total": self.family_stars_total,
            "chooser": chooser,
            "chooser_name": self.persons[chooser].name if chooser in self.persons else None,
            "last": last,
            "experiences": self.experiences,
        }

    # --------------------------------------------------------------- Zuteilung

    @property
    def auto_assign(self) -> bool:
        """Ob neue Termine automatisch zugeteilt werden (Einstellung unter „Konfigurieren“)."""
        return bool(self.entry.options.get(CONF_AUTO_ASSIGN, False))

    async def async_auto_assign(self, day: date | None = None) -> int:
        """Offene Termine ohne Person verteilen. Von Hand Zugeteiltes bleibt, wie es ist."""
        day = day or self.today()
        if not self.persons or not self._pending(day):
            return 0
        async with self._assign_lock:
            tz = dt_util.get_default_time_zone()
            day_start = datetime.combine(day, time(), tz)
            busy, shares = await self._async_assign_context(day, day_start, day_start + timedelta(days=1))
            # Erst nach dem Lesen der Kalender auswählen: inzwischen kann sich etwas geändert haben
            loads = self._week_loads(day)
            assigned = 0
            # Lange Aufgaben zuerst, damit sich die Last gleichmäßig verteilt
            for occ in sorted(self._pending(day), key=lambda o: (-self.minutes_of(o), o.due, o.task_id)):
                task = self.tasks[occ.task_id]
                minutes = self.minutes_of(occ)
                person = self._choose(task, loads, shares, busy, window_for(day, task.time_of_day, tz), minutes)
                if person:
                    occ.assignee = person
                    loads[person] += minutes
                    assigned += 1
            if assigned:
                await self._commit()
            return assigned

    def _assignable(self, occ: Occurrence) -> bool:
        """Offen, ohne Person, nicht von Hand zugeteilt und die Aufgabe gibt es noch."""
        return occ.status == OPEN and occ.assignee is None and not occ.manual and occ.task_id in self.tasks

    def _pending(self, day: date) -> list[Occurrence]:
        return [o for o in self.occurrences.values() if self._assignable(o) and o.due <= day.isoformat()]

    def _choose(
        self,
        task: Task,
        loads: dict[str, float],
        shares: dict[str, float],
        busy: dict[str, list[tuple[datetime, datetime]]],
        window: tuple[datetime, datetime] | None,
        minutes: int | None = None,
    ) -> str | None:
        day = window[0].date() if window is not None else self.today()
        candidates = [
            p for p in (task.eligible or list(self.persons)) if p in self.persons and not self.person_away(p, day)
        ]
        if window is not None:
            candidates = [p for p in candidates if not is_busy(busy.get(p, []), *window, self.persons[p].buffer)]
        factors = {p: self._preference_factor(p, task) for p in candidates}
        return pick_assignee(candidates, loads, shares, task.duration if minutes is None else minutes, factors)

    def _week_loads(self, day: date) -> dict[str, float]:
        """Minuten pro Person in der Woche von `day`: offen Zugeteiltes plus Erledigtes.

        Eigene Pflichten zählen nicht: sie sind keine gemeinsame Hausarbeit.
        """
        monday = day - timedelta(days=day.weekday())
        first, last = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
        loads = dict.fromkeys(self.persons, 0.0)
        for occ in self.occurrences.values():
            task = self.tasks.get(occ.task_id)
            if task is None or self._owner(task) is not None:
                continue
            if occ.status == OPEN and occ.assignee in loads and occ.due <= last:
                loads[occ.assignee] += self.minutes_of(occ)
            elif occ.status == DONE and occ.done_by in loads and first <= (occ.done_at or "")[:10] <= last:
                loads[occ.done_by] += self.minutes_of(occ)
        return loads

    async def _async_assign_context(
        self, day: date, start: datetime, end: datetime
    ) -> tuple[dict[str, list[tuple[datetime, datetime]]], dict[str, float]]:
        """Termine (ohne ganztägige) und Anteile aller Personen für die Zuteilung."""
        tz = dt_util.get_default_time_zone()
        wanted: set[str] = set()
        for person in self.persons.values():
            wanted.update(person.calendars)
            if person.load_calendar and person.load_keywords:
                wanted.add(person.load_calendar)
        # Etwas mehr lesen, damit auch der Puffer um Termine am Rand zählt
        pad = timedelta(minutes=MAX_BUFFER)
        events = await self._async_calendar_events(wanted, start - pad, end + pad)
        day_start = datetime.combine(day, time(), tz)
        day_end = day_start + timedelta(days=1)
        busy: dict[str, list[tuple[datetime, datetime]]] = {}
        shares: dict[str, float] = {}
        for person in self.persons.values():
            busy[person.id] = [
                (ev_start, ev_end)
                for calendar_id in person.calendars
                for ev_start, ev_end, all_day, _ in _spans(events.get(calendar_id, []), tz)
                if not all_day
            ]
            share = self.share_of(person, day)
            if person.load_calendar and person.load_keywords:
                for ev_start, ev_end, _, summary in _spans(events.get(person.load_calendar, []), tz):
                    if ev_start < day_end and ev_end > day_start and matches_keyword(summary, person.load_keywords):
                        share = share * person.load_share / 100
                        break
            shares[person.id] = share
        return busy, shares

    async def _async_calendar_events(self, entity_ids: set[str], start: datetime, end: datetime) -> dict[str, list]:
        """Termine aus Kalendern lesen. Fehlt ein Kalender oder klappt es nicht, gilt: keine Termine."""
        present = sorted(e for e in entity_ids if self.hass.states.get(e) is not None)
        if not present or not self.hass.services.has_service("calendar", "get_events"):
            return {}
        try:
            response = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {"start_date_time": start, "end_date_time": end},
                target={"entity_id": present},
                blocking=True,
                return_response=True,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.warning("Kalender konnten nicht gelesen werden: %s", err)
            return {}
        return {entity_id: list((data or {}).get("events") or []) for entity_id, data in (response or {}).items()}


def _spans(events: list, tz: tzinfo) -> list[tuple[datetime, datetime, bool, str | None]]:
    """Kalendertermine als (Beginn, Ende, ganztägig, Titel); Unlesbares wird übersprungen."""
    result = []
    for event in events:
        if not isinstance(event, dict):
            continue
        start, start_all_day = _point(event.get("start"), tz)
        end, _ = _point(event.get("end"), tz)
        if start is None or end is None:
            continue
        result.append((start, end, start_all_day, event.get("summary")))
    return result


def _parse(value: str) -> datetime:
    """Gespeicherten Zeitpunkt lesen; ohne Zeitzone gilt die von Home Assistant."""
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return dt_util.now()
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_util.get_default_time_zone())


def _point(value: Any, tz: tzinfo) -> tuple[datetime | None, bool]:
    """Zeitpunkt eines Kalenderfelds und ob es nur ein Datum ist (ganztägig)."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=tz)), False
    if isinstance(value, date):
        return datetime.combine(value, time(), tz), True
    if isinstance(value, str):
        if len(value) == 10:
            try:
                return datetime.combine(date.fromisoformat(value), time(), tz), True
            except ValueError:
                return None, False
        parsed = dt_util.parse_datetime(value)
        if parsed is not None:
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)), False
    return None, False
