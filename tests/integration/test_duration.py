"""Zeitaufwand nur für einen Termin korrigieren. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.hausmanager.models import duration_bounds

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)

SAMPLE = {
    "persons": [{"name": "Alex"}, {"name": "Kim", "child": True, "color": "#ff9800", "share": 50}],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 20},
        {"name": "Beispiel halb", "rhythm": "daily", "duration": 20, "point_weight": "half"},
        {"name": "Beispiel kurz", "rhythm": "daily", "duration": 7},
    ],
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(hass: HomeAssistant, freezer: FrozenDateTimeFactory, options: dict | None = None) -> MockConfigEntry:
    freezer.move_to(SATURDAY)
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={}, options=options or {})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "import_data", SAMPLE, blocking=True, return_response=True)
    await _settle(hass, freezer)
    return entry


def _open(entry: MockConfigEntry, task_id: str) -> Any:
    return next(o for o in entry.runtime_data.occurrences.values() if o.task_id == task_id and o.status == "open")


async def _set(hass: HomeAssistant, occ_id: str, minutes: int | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"occurrence_id": occ_id}
    if minutes is not None:
        data["minutes"] = minutes
    return await hass.services.async_call(DOMAIN, "set_duration", data, blocking=True, return_response=True)


def test_bounds_are_30_minutes_up_and_down() -> None:
    assert duration_bounds(20) == (5, 50)
    assert duration_bounds(60) == (30, 90)
    assert duration_bounds(5) == (5, 35)
    assert duration_bounds(3) == (3, 33)


async def test_open_item_gets_its_own_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_taglich")

    result = await _set(hass, occ.id, 30)
    assert (result["duration"], result["points"], result["delta"]) == (30, 6, 0)
    assert (occ.duration, occ.duration_at is not None) == (30, True)
    item = next(i for i in manager.board()["items"] if i["id"] == occ.id)
    assert (item["duration"], item["points"], item["base_duration"], item["duration_min"], item["duration_max"]) == (
        30,
        6,
        20,
        5,
        50,
    )
    assert item["can_adjust"] is True
    # Der Katalog bleibt, wie er ist
    assert manager.tasks["beispiel_taglich"].duration == 20

    # Abhaken schreibt die Punkte nach dem korrigierten Zeitaufwand gut
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "kim"}, blocking=True)
    assert (occ.points, manager.persons["kim"].points) == (6, 6)

    # Am nächsten Tag gilt wieder der Katalogwert
    freezer.move_to(SATURDAY + timedelta(days=1))
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    nxt = _open(entry, "beispiel_taglich")
    assert nxt.duration is None and manager.minutes_of(nxt) == 20


async def test_limits(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_taglich")
    for minutes in (4, 51):
        with pytest.raises(ServiceValidationError):
            await _set(hass, occ.id, minutes)
    assert occ.duration is None
    # Zurück auf den Katalogwert: gleich der Dauer, 0 oder ohne Angabe
    await _set(hass, occ.id, 10)
    await _set(hass, occ.id, 20)
    assert occ.duration is None
    await _set(hass, occ.id, 15)
    await _set(hass, occ.id)
    assert occ.duration is None


async def test_half_weight_follows(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_halb")
    result = await _set(hass, occ.id, 30)
    assert result["points"] == 3  # halbe Dauer: 15 min


async def test_done_item_changes_points_this_week(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_taglich")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)
    assert (occ.points, manager.persons["alex"].points, manager.week_points("alex")) == (4, 4, 4)

    result = await _set(hass, occ.id, 10)
    assert (result["points"], result["delta"], result["person"], result["week_points"]) == (2, -2, "alex", 2)
    assert (occ.points, manager.persons["alex"].points, manager.week_points("alex")) == (2, 2, 2)
    result = await _set(hass, occ.id)
    assert (result["delta"], manager.persons["alex"].points) == (2, 4)

    # Rückgängig nimmt genau die Punkte zurück, die gerade gelten
    await _set(hass, occ.id, 30)
    await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": occ.id}, blocking=True)
    assert manager.persons["alex"].points == 0
    assert occ.duration == 30  # die Korrektur bleibt am offenen Termin


async def test_closed_week_stays(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_taglich")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "alex"}, blocking=True)
    freezer.move_to(SATURDAY + timedelta(days=2))  # Montag: neue Woche
    await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)
    assert manager.can_adjust(occ) is False
    with pytest.raises(ServiceValidationError):
        await _set(hass, occ.id, 30)
    assert occ.points == 4


async def test_week_minutes_use_the_correction(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_taglich")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": occ.id, "person": "kim"}, blocking=True)
    before = manager._week_loads(SATURDAY.date())["kim"]
    await _set(hass, occ.id, 30)
    assert manager._week_loads(SATURDAY.date())["kim"] == before + 10


async def test_websocket_for_everyone(
    hass: HomeAssistant, hass_ws_client: Any, hass_read_only_access_token: str, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_kurz")
    await client.send_json_auto_id({"type": "hausmanager/set_duration", "occurrence_id": occ.id, "minutes": 10})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert (msg["result"]["duration"], msg["result"]["points"]) == (10, 2)
    assert occ.duration == 10 and occ.duration_user is not None

    await client.send_json_auto_id({"type": "hausmanager/set_duration", "occurrence_id": occ.id, "minutes": 11})
    msg = await client.receive_json()
    assert msg["success"] and occ.duration == 11
    await client.send_json_auto_id({"type": "hausmanager/set_duration", "occurrence_id": occ.id, "minutes": 38})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "invalid"

    await client.send_json_auto_id({"type": "hausmanager/set_duration", "occurrence_id": occ.id, "minutes": None})
    msg = await client.receive_json()
    assert msg["success"] and occ.duration is None
