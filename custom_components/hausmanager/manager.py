"""Zentrale Verwaltung: Speicher, Personen, Aufgaben, Tagesplan, Punkte."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import (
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
    ON_DEMAND,
    OPEN,
    SKIPPED,
    Occurrence,
    Person,
    Task,
    can_postpone,
    check_person,
    check_task,
    gem_name,
    is_due,
    level_for,
    milestones,
    weekday_index,
)

_LOGGER = logging.getLogger(__name__)

PERSON_FIELDS = {"id", "name", "child", "color", "person_entity"}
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

    # ---------------------------------------------------------------- Speicher

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.persons = {p["id"]: Person.from_dict(p) for p in data.get("persons", [])}
        self.tasks = {t["id"]: Task.from_dict(t) for t in data.get("tasks", [])}
        self.occurrences = {o["id"]: Occurrence.from_dict(o) for o in data.get("occurrences", [])}
        self._entity_signature = self.entity_signature()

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
        """Fällige Termine für `day` anlegen. Pro Aufgabe höchstens ein offener."""
        day = day or self.today()
        created = 0
        for task in self.tasks.values():
            if is_due(task, day) and not self._has_open(task.id):
                occ = Occurrence(task_id=task.id, due=day.isoformat(), assignee=self._initial_assignee(task))
                self.occurrences[occ.id] = occ
                created += 1
        self._prune(day)
        await self._commit()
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
        )
        self.occurrences[occ.id] = occ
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
        self._check_person(person_id)
        occ = self.get_occurrence(occ_id)
        occ.assignee = person_id
        await self._commit()
