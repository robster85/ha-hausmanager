"""Änderungen an Aufgaben ziehen die Termine von heute nach. Alle Daten sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # UTC; in der Test-Zeitzone Samstag, 10 Uhr (KW 51, ungerade)

TASKS = [
    {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10},
    {"name": "Beispiel A", "rhythm": "biweekly", "duration": 15, "weekday": "sat", "week_parity": "odd"},
    {"name": "Beispiel B", "rhythm": "biweekly", "duration": 15, "weekday": "sat", "week_parity": "even"},
]
PERSONS = [{"name": "Alex"}, {"name": "Kim"}]


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options={"auto_assign": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        DOMAIN, "import_data", {"persons": PERSONS, "tasks": TASKS}, blocking=True, return_response=True
    )
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    return entry


def _occs(entry: MockConfigEntry, task_id: str, status: str = "open") -> list[Any]:
    return [o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == status]


async def _set_task(hass: HomeAssistant, **fields: Any) -> None:
    await hass.services.async_call(DOMAIN, "set_task", fields, blocking=True, return_response=True)
    await hass.async_block_till_done()


async def test_parity_switch_moves_today(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    assert len(_occs(entry, "beispiel_a")) == 1 and not _occs(entry, "beispiel_b")

    await _set_task(hass, task_id="beispiel_a", week_parity="even")
    await _set_task(hass, task_id="beispiel_b", week_parity="odd")
    assert not _occs(entry, "beispiel_a")
    [new] = _occs(entry, "beispiel_b")
    assert new.due == "2026-12-19"
    assert new.assignee in ("alex", "kim")  # gleich automatisch verteilt


async def test_no_second_occurrence_after_done(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    [occ] = _occs(entry, "beispiel_a")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)
    await _set_task(hass, task_id="beispiel_a", week_parity="even")
    await _set_task(hass, task_id="beispiel_a", week_parity="odd")
    assert not _occs(entry, "beispiel_a")
    assert len(_occs(entry, "beispiel_a", "done")) == 1


async def test_touched_occurrence_stays(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    [occ] = _occs(entry, "beispiel_a")
    await hass.services.async_call(DOMAIN, "assign", {"occurrence_id": occ.id, "person": "kim"}, blocking=True)
    await _set_task(hass, task_id="beispiel_a", active=False)
    assert [o.id for o in _occs(entry, "beispiel_a")] == [occ.id]


async def test_pause_removes_untouched_and_resume_brings_back(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    entry = await _setup(hass, freezer)
    await _set_task(hass, task_id="beispiel_taglich", active=False)
    assert not _occs(entry, "beispiel_taglich")
    await _set_task(hass, task_id="beispiel_taglich", active=True)
    assert len(_occs(entry, "beispiel_taglich")) == 1
    # generate am selben Tag legt nichts doppelt an
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert len(_occs(entry, "beispiel_taglich")) == 1
