"""Anzeigedaten und Bedienung für die Dashboard-Karte. Alle Personen und Aufgaben sind erfunden."""

from datetime import datetime, timedelta
from typing import Any

import pytest
import voluptuous as vol
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)  # in der Test-Zeitzone ebenfalls Samstag

SAMPLE = {
    "persons": [
        {"name": "Alex", "calendars": ["calendar.beispiel"], "buffer": 15},
        {"name": "Kim", "child": True, "color": "#ff9800", "share": 50},
    ],
    "tasks": [
        {"name": "Beispiel täglich", "rhythm": "daily", "duration": 10, "icon": "mdi:broom"},
        {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat", "eligible": ["kim"]},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5, "icon": "mdi:washing-machine"},
        {"name": "Beispiel monatlich", "rhythm": "monthly", "duration": 15, "max_postpone_days": 2},
    ],
}

PERSON_KEYS = {
    "id",
    "name",
    "child",
    "color",
    "points",
    "show_points",
    "away",
    "away_until",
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
}
ITEM_KEYS = {
    "id",
    "base_duration",
    "duration_min",
    "duration_max",
    "can_adjust",
    "task_id",
    "name",
    "category",
    "icon",
    "duration",
    "points",
    "time_of_day",
    "due",
    "late",
    "status",
    "assignee",
    "done_by",
    "done_at",
    "earned",
    "from_family",
    "manual",
    "postponed",
    "can_postpone",
    "max_postpone_days",
    "pulled_from",
    "until",
    "reason",
    "resolved",
    "claim_until",
}


async def _settle(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Die verzögerte Neuladung nach Änderungen an Personen/Knöpfen abwarten."""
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
    await hass.async_block_till_done()


async def _next_board(client: Any) -> dict[str, Any]:
    msg = await client.receive_json()
    assert msg["type"] == "event"
    return msg["event"]


async def _board_where(client: Any, loaded: bool) -> dict[str, Any]:
    """Stände überspringen, bis einer passt (Einrichten schickt mehrere)."""
    for _ in range(10):
        board = await _next_board(client)
        if board["loaded"] is loaded:
            return board
    raise AssertionError("kein passender Stand")


async def test_board_subscription(hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory) -> None:
    client = await hass_ws_client(hass)  # vor dem Zeitsprung, sonst ist das Token abgelaufen
    entry = await _setup(hass, freezer)
    await client.send_json_auto_id({"type": "hausmanager/board/subscribe"})
    assert (await client.receive_json())["success"]
    board = await _next_board(client)

    assert (board["loaded"], board["today"], board["season"], board["season_week"], board["season_weeks"]) == (
        True,
        "2026-12-19",
        1,
        1,
        26,
    )
    assert board["auto_assign"] is False  # Automatik ist anfangs aus
    assert board["own_duties"] is False
    assert board["age_rule"] is False
    # Nur Anzeigedaten: nie Anteile, Kalender, Puffer oder Stichworte
    assert [p["id"] for p in board["persons"]] == ["alex", "kim"]
    assert all(set(p) == PERSON_KEYS for p in board["persons"])
    assert "share" not in str(board) and "calendar" not in str(board) and "buffer" not in str(board)
    assert board["items"] and all(set(i) == ITEM_KEYS for i in board["items"])
    assert board["on_demand"] == [
        {
            "task_id": "beispiel_bedarf",
            "name": "Beispiel Bedarf",
            "category": "Allgemein",
            "icon": "mdi:washing-machine",
            "duration": 5,
            "points": 1,
        }
    ]
    daily = next(i for i in board["items"] if i["task_id"] == "beispiel_taglich")
    assert (daily["icon"], daily["status"], daily["late"], daily["can_postpone"], daily["points"]) == (
        "mdi:broom",
        "open",
        0,
        True,
        2,
    )

    # Jede Änderung schickt den neuen Stand
    occ = _open(entry, "beispiel_samstag")
    await _call(hass, "complete", occurrence_id=occ.id, person="kim")
    board = await _next_board(client)
    item = next(i for i in board["items"] if i["id"] == occ.id)
    assert (item["status"], item["done_by"], item["earned"], item["assignee"]) == ("done", "kim", 4, "kim")
    kim = next(p for p in board["persons"] if p["id"] == "kim")
    assert kim["week_points"] == 4


async def test_board_follows_the_config_entry(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    freezer.move_to(SATURDAY)
    assert await async_setup_component(hass, DOMAIN, {})
    await client.send_json_auto_id({"type": "hausmanager/board/subscribe"})
    assert (await client.receive_json())["success"]
    assert await _next_board(client) == {"loaded": False, "can_maintain": True}

    # Das Abo übersteht Einrichten und Entladen des Eintrags
    entry = MockConfigEntry(domain=DOMAIN, title="Hausmanager", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    board = await _board_where(client, loaded=True)
    assert (board["persons"], board["items"], board["on_demand"]) == ([], [], [])

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await _board_where(client, loaded=False) == {"loaded": False, "can_maintain": True}
    await client.send_json_auto_id({"type": "hausmanager/complete", "occurrence_id": "gibt_es_nicht"})
    msg = await client.receive_json()
    assert (msg["success"], msg["error"]["code"]) == (False, "not_loaded")


async def test_complete_returns_effects(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_samstag")

    await client.send_json_auto_id({"type": "hausmanager/complete", "occurrence_id": occ.id, "person": "kim"})
    msg = await client.receive_json()
    assert msg["success"]
    effects = msg["result"]
    assert (effects["occurrence_id"], effects["person"], effects["points"], effects["week_points"]) == (
        occ.id,
        "kim",
        4,
        4,
    )
    for key in ("goal", "full", "capped", "was_capped", "gained", "reached", "bonus_star", "bonus_pot", "stars"):
        assert key in effects
    assert (effects["gained"], effects["was_capped"], effects["level"], effects["gems"]) == (
        int(effects["reached"]),
        False,
        1,
        [],
    )

    # Ein zweites Abhaken ändert nichts
    await client.send_json_auto_id({"type": "hausmanager/complete", "occurrence_id": occ.id, "person": "alex"})
    msg = await client.receive_json()
    assert msg["result"] == {"occurrence_id": occ.id, "task_id": "beispiel_samstag", "already_done": True}
    assert entry.runtime_data.persons["alex"].points == 0

    await client.send_json_auto_id({"type": "hausmanager/complete", "occurrence_id": "gibt_es_nicht"})
    msg = await client.receive_json()
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid")

    await client.send_json_auto_id(
        {"type": "hausmanager/complete", "occurrence_id": _open(entry, "beispiel_taglich").id, "person": "niemand"}
    )
    msg = await client.receive_json()
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid")


async def test_undo_skip(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_monatlich")
    task = manager.tasks["beispiel_monatlich"]
    before = task.last_done

    await _call(hass, "skip", occurrence_id=occ.id)
    assert (occ.status, task.last_done) == ("skipped", "2026-12-19")

    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.status, occ.done_at, task.last_done) == ("open", None, before)
    assert any(i["id"] == occ.id for i in manager.board()["items"])


async def test_undo_postpone(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    occ = _open(entry, "beispiel_monatlich")

    await _call(hass, "postpone", occurrence_id=occ.id, days=1)
    assert (occ.due, occ.postponed) == ("2026-12-20", 1)
    assert not any(i["id"] == occ.id for i in manager.board()["items"])

    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.due, occ.postponed, occ.prev_due, occ.status) == ("2026-12-19", 0, None, "open")

    # Ohne Aufschieben ändert Rückgängig an einem offenen Termin nichts
    await _call(hass, "undo", occurrence_id=occ.id)
    assert (occ.due, occ.postponed, occ.status) == ("2026-12-19", 0, "open")


async def test_assign_by_hand_and_back(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    occ = _open(entry, "beispiel_taglich")
    before = (occ.assignee, occ.manual)

    await _call(hass, "assign", occurrence_id=occ.id, person="kim")
    assert (occ.assignee, occ.manual) == ("kim", True)
    item = next(i for i in entry.runtime_data.board()["items"] if i["id"] == occ.id)
    assert (item["assignee"], item["manual"]) == ("kim", True)

    # Rückgängig auf der Karte stellt die automatische Zuteilung wieder her (ohne Person: Familienliste)
    back = {"person": before[0]} if before[0] else {}
    await _call(hass, "assign", occurrence_id=occ.id, manual=before[1], **back)
    assert (occ.assignee, occ.manual) == before

    await _call(hass, "complete", occurrence_id=occ.id, person="alex")
    with pytest.raises(ServiceValidationError):
        await _call(hass, "assign", occurrence_id=occ.id, person="kim")


async def test_task_icon(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    assert manager.tasks["beispiel_taglich"].icon == "mdi:broom"
    assert manager.tasks["beispiel_samstag"].icon is None

    await _call(hass, "set_task", task_id="beispiel_samstag", icon="mdi:flower")
    assert manager.tasks["beispiel_samstag"].icon == "mdi:flower"
    await _call(hass, "set_task", task_id="beispiel_samstag", icon="")
    assert manager.tasks["beispiel_samstag"].icon is None
    with pytest.raises((vol.Invalid, ServiceValidationError)):
        await _call(hass, "set_task", task_id="beispiel_samstag", icon="flower")
    assert manager.tasks["beispiel_samstag"].icon is None
    exported = await hass.services.async_call(DOMAIN, "export_data", {}, blocking=True, return_response=True)
    assert next(t for t in exported["tasks"] if t["id"] == "beispiel_taglich")["icon"] == "mdi:broom"


async def test_card_is_served(hass: HomeAssistant, hass_client_no_auth: Any, freezer: FrozenDateTimeFactory) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.data[DATA_EXTRA_MODULE_URL] = set()  # steht sonst im Frontend, das hier fehlt
    await _setup(hass, freezer)

    assert hass.data[DATA_EXTRA_MODULE_URL] == {
        "/hausmanager_static/hausmanager-card.js?v=0.17.0",
        "/hausmanager_static/hausmanager-einkauf-card.js?v=0.17.0",
    }
    client = await hass_client_no_auth()  # ohne Anmeldung, wie jede Datei des Frontends
    response = await client.get("/hausmanager_static/hausmanager-card.js")
    assert response.status == 200
    text = await response.text()
    assert 'customElements.define("hausmanager-card"' in text
    assert 'const CARD_VERSION = "0.17.0"' in text
    response = await client.get("/hausmanager_static/hausmanager-einkauf-card.js")
    assert response.status == 200
    text = await response.text()
    assert 'customElements.define("hausmanager-einkauf-card"' in text
    assert 'const EINKAUF_VERSION = "0.17.0"' in text


async def test_card_needs_no_frontend(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    assert await async_setup_component(hass, "http", {})
    entry = await _setup(hass, freezer)  # ohne Frontend nur eine Warnung
    assert entry.runtime_data.board()["loaded"] is True
