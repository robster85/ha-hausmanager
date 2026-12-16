"""Vorlieben: Bewertungsrunde und automatische Zuteilung. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)

PERSONS = [{"name": "Alex"}, {"name": "Kim"}, {"name": "Sam", "child": True, "share": 50}]
TASKS = [
    {"name": "Beispiel eins", "rhythm": "daily", "duration": 10, "icon": "mdi:broom"},
    {"name": "Beispiel zwei", "rhythm": "daily", "duration": 10, "category": "Bad"},
    {"name": "Beispiel drei", "rhythm": "daily", "duration": 10, "eligible": ["alex", "kim"]},
    {"name": "Beispiel fest", "rhythm": "daily", "duration": 10, "default_assignee": "sam"},
    {"name": "Beispiel allein", "rhythm": "daily", "duration": 10, "eligible": ["kim"]},
    {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5},
]


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    persons: list[dict] | None = None,
    tasks: list[dict] | None = None,
) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    data = {"persons": persons or PERSONS, "tasks": tasks or TASKS}
    await hass.services.async_call(DOMAIN, "import_data", data, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


async def _prefer(hass: HomeAssistant, person: str, task_id: str, preference: str) -> None:
    await hass.services.async_call(
        DOMAIN, "set_preference", {"person": person, "task_id": task_id, "preference": preference}, blocking=True
    )
    await hass.async_block_till_done()


async def test_preferences_for_the_rating_round(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    entry = await _setup(hass, freezer)
    await _prefer(hass, "alex", "beispiel_zwei", "like")
    await _prefer(hass, "alex", "beispiel_eins", "neutral")

    await client.send_json_auto_id({"type": "hausmanager/preferences"})
    msg = await client.receive_json()
    assert msg["success"]
    persons = {p["id"]: p for p in msg["result"]["persons"]}
    assert list(persons) == ["alex", "kim", "sam"]
    # Nur Aufgaben, die die Automatik der Person geben kann: nichts fest Zugeteiltes, nur wer infrage kommt
    tasks = {p: [t["task_id"] for t in persons[p]["tasks"]] for p in persons}
    assert tasks == {  # nach Kategorie, dann Name
        "alex": ["beispiel_bedarf", "beispiel_drei", "beispiel_eins", "beispiel_zwei"],
        "kim": ["beispiel_bedarf", "beispiel_drei", "beispiel_eins", "beispiel_zwei"],
        "sam": ["beispiel_bedarf", "beispiel_eins", "beispiel_zwei"],
    }
    alex = {t["task_id"]: t for t in persons["alex"]["tasks"]}
    assert set(alex["beispiel_eins"]) == {"task_id", "name", "category", "icon", "duration", "active", "preference"}
    assert (alex["beispiel_zwei"]["preference"], alex["beispiel_eins"]["preference"]) == ("like", "neutral")
    assert alex["beispiel_drei"]["preference"] is None
    # Keine Anteile, Kalender oder Stichworte
    assert set(persons["alex"]) == {"id", "name", "color", "tasks"}

    # Export und Neustart behalten die Vorlieben
    exported = await hass.services.async_call(DOMAIN, "export_data", {}, blocking=True, return_response=True)
    assert next(p for p in exported["persons"] if p["id"] == "alex")["prefs"] == {
        "beispiel_zwei": "like",
        "beispiel_eins": "neutral",
    }
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.persons["alex"].prefs == {"beispiel_zwei": "like", "beispiel_eins": "neutral"}


async def test_what_cannot_be_rated(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    for person, task_id, preference, error in (
        ("sam", "beispiel_fest", "like", "nie automatisch"),
        ("sam", "beispiel_drei", "like", "nie automatisch"),
        ("kim", "beispiel_allein", "like", "nie automatisch"),
        ("niemand", "beispiel_eins", "like", "Unbekannte Person"),
        ("alex", "gibt_es_nicht", "like", "Unbekannte Aufgabe"),
    ):
        with pytest.raises(ServiceValidationError, match=error):
            await _prefer(hass, person, task_id, preference)
    with pytest.raises(vol.Invalid):
        await _prefer(hass, "alex", "beispiel_eins", "love")
    assert all(not p.prefs for p in entry.runtime_data.persons.values())

    # Wird die Aufgabe entfernt, verschwindet auch die Vorliebe
    await _prefer(hass, "alex", "beispiel_eins", "dislike")
    await hass.services.async_call(DOMAIN, "remove_task", {"task_id": "beispiel_eins"}, blocking=True)
    assert entry.runtime_data.persons["alex"].prefs == {}


async def test_import_sets_preferences(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    await hass.services.async_call(
        DOMAIN,
        "import_data",
        {"persons": [{"id": "kim", "prefs": {"beispiel_eins": "like", "beispiel_zwei": "dislike"}}]},
        blocking=True,
        return_response=True,
    )
    assert entry.runtime_data.persons["kim"].prefs == {"beispiel_eins": "like", "beispiel_zwei": "dislike"}
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "import_data",
            {"persons": [{"id": "kim", "prefs": {"beispiel_eins": "sehr"}}]},
            blocking=True,
            return_response=True,
        )


async def test_preferences_steer_but_do_not_reduce_work(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    persons = [{"name": "Alex"}, {"name": "Kim"}]
    tasks = [{"name": f"Beispiel {n}", "rhythm": "daily", "duration": 10} for n in range(1, 7)]
    entry = await _setup(hass, freezer, persons, tasks)
    manager = entry.runtime_data

    async def assign() -> dict[str, str | None]:
        for occ in manager.occurrences.values():
            occ.assignee, occ.manual = None, False
        await hass.services.async_call(DOMAIN, "auto_assign", {}, blocking=True, return_response=True)
        return {o.task_id: o.assignee for o in manager.occurrences.values()}

    # Ohne Vorlieben: abwechselnd
    plain = await assign()
    assert [plain[f"beispiel_{n}"] for n in range(1, 7)] == ["alex", "kim"] * 3

    # Kim mag 1 und 2, Alex macht 3 und 4 lieber nicht: die Verteilung folgt, die Menge bleibt gleich.
    # Die Wochenlast bleibt die Hauptregel, deshalb wandert nicht alles.
    for task_id in ("beispiel_1", "beispiel_2"):
        await _prefer(hass, "kim", task_id, "like")
    for task_id in ("beispiel_3", "beispiel_4"):
        await _prefer(hass, "alex", task_id, "dislike")
    steered = await assign()
    assert (steered["beispiel_1"], steered["beispiel_3"]) == ("kim", "kim")
    assert list(steered.values()).count("alex") == 3

    # Mit Wochenlast, wie mitten in der Woche: dann setzt sich die Vorliebe durch
    for occ in manager.occurrences.values():
        occ.assignee, occ.manual = None, False
    done = [{"name": f"Beispiel erledigt {n}", "rhythm": "on_demand", "duration": 60} for n in range(4)]
    await hass.services.async_call(DOMAIN, "import_data", {"tasks": done}, blocking=True, return_response=True)
    for n, person in enumerate(("alex", "alex", "kim", "kim")):
        result = await hass.services.async_call(
            DOMAIN,
            "trigger",
            {"task_id": f"beispiel_erledigt_{n}", "person": person},
            blocking=True,
            return_response=True,
        )
        await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": result["occurrence_id"]}, blocking=True)
    await hass.services.async_call(DOMAIN, "auto_assign", {}, blocking=True, return_response=True)
    mid_week = {o.task_id: o.assignee for o in manager.occurrences.values() if o.status == "open"}
    assert (mid_week["beispiel_1"], mid_week["beispiel_2"]) == ("kim", "kim")
    assert mid_week["beispiel_3"] == "kim"
    assert list(mid_week.values()).count("alex") == 3

    # Wer alles „lieber nicht“ wählt, bekommt genauso viel wie ohne Vorlieben
    # Die Woche wieder leer: Erledigtes bleibt beim Löschen einer Aufgabe, deshalb direkt entfernen
    for n in range(4):
        await hass.services.async_call(DOMAIN, "remove_task", {"task_id": f"beispiel_erledigt_{n}"}, blocking=True)
    for occ_id in [o.id for o in manager.occurrences.values() if o.task_id.startswith("beispiel_erledigt_")]:
        del manager.occurrences[occ_id]
    for n in range(1, 7):
        await _prefer(hass, "alex", f"beispiel_{n}", "dislike")
    for n in range(1, 7):
        await _prefer(hass, "kim", f"beispiel_{n}", "neutral")
    assert await assign() == plain
