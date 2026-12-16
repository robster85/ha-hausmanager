"""Zentrale Verwaltung: Speicher, Personen, Aufgaben, Tagesplan, Punkte."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
    CONF_AUTO_ASSIGN,
    EVENT_TASK_COMPLETED,
    EVENT_TASK_UNDONE,
    FAMILY_LIST,
    KEEP_DONE_DAYS,
    RELOAD_DELAY,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .models import (
    DONE,
    GEM_EVERY,
    MAX_BUFFER,
    ON_DEMAND,
    ON_DEMAND_WINDOW,
    OPEN,
    SKIPPED,
    Occurrence,
    Person,
    Task,
    can_postpone,
    check_person,
    check_task,
    gem_name,
    is_busy,
    is_due,
    level_for,
    matches_keyword,
    milestones,
    pick_assignee,
    weekday_index,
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
}
TASK_FIELDS = {
    "id",
    "name",
    "rhythm",
    "duration",
    "category",
    "weekday",
    "week_parity",
    "time_of_day",
    "eligible",
    "default_assignee",
    "max_postpone_days",
    "area",
    "trigger_hint",
    "active",
}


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
        self._listeners: list[Callable[[], None]] = []
        self._entity_signature: tuple = ()
        self._reload_unsub: CALLBACK_TYPE | None = None
        # Zuteilungen nacheinander, weil dazwischen Kalender gelesen werden
        self._assign_lock = asyncio.Lock()

    # ---------------------------------------------------------------- Speicher

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.persons = {p["id"]: Person.from_dict(p) for p in data.get("persons", [])}
        self.tasks = {t["id"]: Task.from_dict(t) for t in data.get("tasks", [])}
        self.occurrences = {o["id"]: Occurrence.from_dict(o) for o in data.get("occurrences", [])}
        self._fill_last_generated()
        self._entity_signature = self.entity_signature()

    def _fill_last_generated(self) -> None:
        """Daten aus 0.1/0.2: der späteste Termin einer Aufgabe gilt als zuletzt erzeugt."""
        for task in self.tasks.values():
            if task.last_generated is None:
                dues = [o.due for o in self.occurrences.values() if o.task_id == task.id]
                task.last_generated = max(dues) if dues else None

    async def async_save(self) -> None:
        await self._store.async_save(self.export())

    def export(self) -> dict[str, Any]:
        return {
            "persons": [p.as_dict() for p in self.persons.values()],
            "tasks": [t.as_dict() for t in self.tasks.values()],
            "occurrences": [o.as_dict() for o in self.occurrences.values()],
        }

    @callback
    def async_shutdown(self) -> None:
        if self._reload_unsub:
            self._reload_unsub()
            self._reload_unsub = None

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

    async def _commit(self) -> None:
        await self.async_save()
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

    def items_for(self, assignee: str | None) -> list[Occurrence]:
        """Offene Termine bis heute plus heute Erledigtes für eine Liste."""
        today = self.today().isoformat()
        result = []
        for occ in self.occurrences.values():
            if occ.assignee != assignee or occ.task_id not in self.tasks:
                continue
            if occ.status == OPEN and occ.due <= today:
                result.append(occ)
            elif occ.status == DONE and (occ.done_at or "")[:10] == today:
                result.append(occ)
        return sorted(result, key=lambda o: (o.status != OPEN, o.due, self.tasks[o.task_id].name))

    def week_points(self, person_id: str) -> int:
        monday = (self.today() - timedelta(days=self.today().weekday())).isoformat()
        return sum(
            o.points
            for o in self.occurrences.values()
            if o.status == DONE and o.done_by == person_id and (o.done_at or "")[:10] >= monday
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

    def _has_open(self, task_id: str) -> bool:
        return any(o.task_id == task_id and o.status == OPEN for o in self.occurrences.values())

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

    def _upsert_task(self, data: dict[str, Any]) -> tuple[Task, bool]:
        data = {k: v for k, v in data.items() if k in TASK_FIELDS}
        if "weekday" in data:
            try:
                data["weekday"] = weekday_index(data["weekday"])
            except ValueError as err:
                raise HausmanagerError(str(err)) from err
        if "eligible" in data:
            data["eligible"] = list(dict.fromkeys(data["eligible"] or []))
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
        return task, existing is None

    async def async_set_task(self, data: dict[str, Any]) -> tuple[Task, bool]:
        """Aufgabe anlegen oder ändern. Gibt (Aufgabe, neu angelegt) zurück."""
        result = self._upsert_task(data)
        await self._commit()
        return result

    async def async_remove_task(self, task_id: str) -> None:
        self.get_task(task_id)
        del self.tasks[task_id]
        for occ_id in [o.id for o in self.occurrences.values() if o.task_id == task_id]:
            del self.occurrences[occ_id]
        await self._commit()

    async def async_import(self, persons: list[dict], tasks: list[dict]) -> dict[str, int]:
        """Mehrere Personen und Aufgaben auf einmal anlegen oder ändern. Alles oder nichts."""
        snapshot = (dict(self.persons), dict(self.tasks))
        counts = {"persons_created": 0, "persons_updated": 0, "tasks_created": 0, "tasks_updated": 0}
        try:
            for data in persons:
                _, created = self._upsert_person(data)
                counts["persons_created" if created else "persons_updated"] += 1
            for data in tasks:
                _, created = self._upsert_task(data)
                counts["tasks_created" if created else "tasks_updated"] += 1
        except HausmanagerError:
            self.persons, self.tasks = snapshot
            raise
        await self._commit()
        return counts

    # ------------------------------------------------------------------ Termine

    async def async_generate(self, day: date | None = None) -> int:
        """Fällige Termine für `day` anlegen.

        Pro Aufgabe höchstens ein offener Termin und höchstens einer pro Tag:
        Wer heute schon abgehakt hat, bekommt nach einem Neustart keinen neuen.
        """
        day = day or self.today()
        created = 0
        for task in self.tasks.values():
            if not is_due(task, day) or task.last_generated == day.isoformat():
                continue
            task.last_generated = day.isoformat()
            if not self._has_open(task.id):
                occ = Occurrence(task_id=task.id, due=day.isoformat(), assignee=self._initial_assignee(task))
                self.occurrences[occ.id] = occ
                created += 1
        self._prune(day)
        await self._commit()
        if self.auto_assign:
            await self.async_auto_assign(day)
        return created

    def _prune(self, day: date) -> None:
        """Erledigte Termine nach einiger Zeit aus dem Speicher entfernen."""
        cutoff = (day - timedelta(days=KEEP_DONE_DAYS)).isoformat()
        stale = [o.id for o in self.occurrences.values() if o.status != OPEN and (o.done_at or o.due)[:10] < cutoff]
        for occ_id in stale:
            del self.occurrences[occ_id]

    async def async_trigger(self, task_id: str, person_id: str | None = None) -> Occurrence:
        """Eine Aufgabe (typisch „bei Bedarf“) für heute auslösen. Nie doppelt offen."""
        task = self.get_task(task_id)
        self._check_person(person_id)
        for occ in self.occurrences.values():
            if occ.task_id == task.id and occ.status == OPEN:
                return occ
        occ = Occurrence(
            task_id=task.id,
            due=self.today().isoformat(),
            assignee=person_id if person_id is not None else self._initial_assignee(task),
            manual=person_id is not None,
        )
        # Sofort eintragen, damit ein zweiter Druck auf den Knopf keinen zweiten Termin anlegt
        self.occurrences[occ.id] = occ
        if occ.assignee is None and self.auto_assign and self.persons:
            async with self._assign_lock:
                # Frei sein muss man in den nächsten Stunden
                now = dt_util.now()
                window = (now, now + ON_DEMAND_WINDOW)
                busy, shares = await self._async_assign_context(now.date(), *window)
                if self._assignable(occ):
                    occ.assignee = self._choose(task, self._week_loads(now.date()), shares, busy, window)
        await self._commit()
        return occ

    async def async_complete(self, occ_id: str, person_id: str | None = None) -> None:
        """Termin abhaken, Punkte gutschreiben, Effekte als Event melden."""
        occ = self.get_occurrence(occ_id)
        if occ.status == DONE:
            return
        task = self.get_task(occ.task_id)
        person_id = person_id or occ.assignee
        self._check_person(person_id)

        occ.status = DONE
        occ.done_by = person_id
        occ.done_at = self.now_iso()
        occ.points = task.points if person_id else 0
        occ.prev_last_done = task.last_done
        task.last_done = self.today().isoformat()

        event: dict[str, Any] = {
            "occurrence_id": occ.id,
            "task_id": task.id,
            "task": task.name,
            "person": person_id,
            "points": occ.points,
            "fireworks": False,
            "gems": [],
        }
        if person_id:
            person = self.persons[person_id]
            before = person.points
            person.points += occ.points
            effects = milestones(before, person.points)
            new_gems = [gem_name(person.gems + i) for i in range(effects["gems"])]
            person.gems += effects["gems"]
            event.update(
                total=person.points,
                level=level_for(person.points),
                fireworks=effects["fireworks"],
                gems=new_gems,
            )
        await self._commit()
        self.hass.bus.async_fire(EVENT_TASK_COMPLETED, event)

    async def async_undo(self, occ_id: str) -> None:
        """Versehentliches Abhaken rückgängig machen, samt Punkten und Edelsteinen."""
        occ = self.get_occurrence(occ_id)
        if occ.status != DONE:
            return
        person = self.persons.get(occ.done_by) if occ.done_by else None
        if person:
            before = person.points
            person.points = max(0, person.points - occ.points)
            lost = before // GEM_EVERY - person.points // GEM_EVERY
            person.gems = max(0, person.gems - lost)
        task = self.tasks.get(occ.task_id)
        if task and task.last_done == (occ.done_at or "")[:10]:
            # Sonst gälte z. B. eine monatliche Aufgabe nach dem Zurücknehmen als erledigt
            task.last_done = occ.prev_last_done
        occ.status = OPEN
        occ.done_by = None
        occ.done_at = None
        occ.points = 0
        await self._commit()
        self.hass.bus.async_fire(EVENT_TASK_UNDONE, {"occurrence_id": occ.id, "task_id": occ.task_id})

    async def async_postpone(self, occ_id: str, days: int) -> None:
        occ = self.get_occurrence(occ_id)
        task = self.get_task(occ.task_id)
        if not can_postpone(task, occ, days):
            raise HausmanagerError(f"„{task.name}“ kann höchstens {task.max_postpone_days} Tage aufgeschoben werden")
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
            # Zählt für den Rhythmus wie erledigt, sonst käme eine monatliche Aufgabe am nächsten Tag wieder
            task.last_done = self.today().isoformat()
        await self._commit()

    async def async_assign(self, occ_id: str, person_id: str | None) -> None:
        """Von Hand zuteilen (None = Familienliste). Die Automatik ändert das nicht mehr."""
        self._check_person(person_id)
        occ = self.get_occurrence(occ_id)
        occ.assignee = person_id
        occ.manual = True
        await self._commit()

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
            for occ in sorted(self._pending(day), key=lambda o: (-self.tasks[o.task_id].duration, o.due, o.task_id)):
                task = self.tasks[occ.task_id]
                person = self._choose(task, loads, shares, busy, window_for(day, task.time_of_day, tz))
                if person:
                    occ.assignee = person
                    loads[person] += task.duration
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
    ) -> str | None:
        candidates = [p for p in (task.eligible or list(self.persons)) if p in self.persons]
        if window is not None:
            candidates = [p for p in candidates if not is_busy(busy.get(p, []), *window, self.persons[p].buffer)]
        return pick_assignee(candidates, loads, shares, task.duration)

    def _week_loads(self, day: date) -> dict[str, float]:
        """Minuten pro Person in der Woche von `day`: offen Zugeteiltes plus Erledigtes."""
        monday = day - timedelta(days=day.weekday())
        first, last = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
        loads = dict.fromkeys(self.persons, 0.0)
        for occ in self.occurrences.values():
            task = self.tasks.get(occ.task_id)
            if task is None:
                continue
            if occ.status == OPEN and occ.assignee in loads and occ.due <= last:
                loads[occ.assignee] += task.duration
            elif occ.status == DONE and occ.done_by in loads and first <= (occ.done_at or "")[:10] <= last:
                loads[occ.done_by] += task.duration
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
            share = float(person.share)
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
