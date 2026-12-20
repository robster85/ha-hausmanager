"""Verlauf: wer wann was erledigt hat. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)

SAMPLE = {
    "persons": [
        {"name": "Alex", "person_entity": "person.beispiel_alex"},
        {"name": "Kim", "child": True, "color": "#ff9800", "share": 50},
    ],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 20, "icon": "mdi:broom"},
        {"name": "Beispiel Kim", "rhythm": "daily", "duration": 10, "default_assignee": "kim", "eligible": ["kim"]},
    ],
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


def _open(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


async def _call(hass: HomeAssistant, service: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True)


async def _history(client: Any, start: str, end: str) -> dict[str, Any]:
    await client.send_json_auto_id({"type": "hausmanager/history", "start": start, "end": end})
    return await client.receive_json()


async def test_history_lists_done_and_skipped(
    hass: HomeAssistant, hass_ws_client: Any, hass_read_only_access_token: str, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    hass.states.async_set("person.beispiel_alex", "home", {"user_id": "beispiel-benutzer"})

    kim_task = _open(entry, "beispiel_kim")
    daily = _open(entry, "beispiel_taglich")
    await _call(hass, "complete", occurrence_id=daily.id, person="alex")
    await _call(hass, "skip", occurrence_id=kim_task.id)
    # Angepasst von einem Benutzer, der zu Alex gehört
    await entry.runtime_data.async_set_duration(daily.id, 30, "beispiel-benutzer")

    msg = await _history(client, "2026-12-14", "2026-12-20")
    assert msg["success"], msg
    entries = msg["result"]["entries"]
    by_task = {e["task_id"]: e for e in entries}
    done = by_task["beispiel_taglich"]
    assert (done["status"], done["done_by"], done["done_by_name"], done["minutes"], done["base"], done["points"]) == (
        "done",
        "alex",
        "Alex",
        30,
        20,
        6,
    )
    assert done["duration_by"] == "alex" and done["duration_at"]
    assert "duration_user" not in done
    assert by_task["beispiel_kim"]["status"] == "skipped"
    # Nur im Zeitraum
    msg = await _history(client, "2026-12-07", "2026-12-13")
    assert msg["result"]["entries"] == []


async def test_history_outlives_the_stored_items(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_taglich")
    await _call(hass, "complete", occurrence_id=occ.id, person="kim")
    helped = _open(entry, "beispiel_kim")
    await _call(hass, "complete", occurrence_id=helped.id, person="alex")

    # Nach 40 Tagen ist der Termin weg, im Verlauf bleibt er
    freezer.move_to(SATURDAY + timedelta(days=40))
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert occ.id not in manager.occurrences
    records = {r["id"]: r for r in manager.archive}
    assert records[occ.id]["name"] == "Beispiel täglich"
    assert records[helped.id]["helped_for"] == "kim"

    msg = await _history(client, "2026-12-14", "2026-12-20")
    assert {e["id"] for e in msg["result"]["entries"]} >= {occ.id, helped.id}

    # Nach einer Saison fällt auch der Eintrag weg
    freezer.move_to(SATURDAY + timedelta(days=26 * 7 + 1))
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert occ.id not in {r["id"] for r in manager.archive}


async def test_history_range_is_checked(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    await _setup(hass, freezer)
    assert not (await _history(client, "2026-12-20", "2026-12-14"))["success"]
    assert not (await _history(client, "2026-01-01", "2026-12-31"))["success"]
    assert not (await _history(client, "gestern", "heute"))["success"]
