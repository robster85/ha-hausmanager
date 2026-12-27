"""Pflege-Ansicht der Karte: Katalog lesen, Aufgaben anlegen, ändern und löschen.

Nur für Admins und freigegebene Benutzer. Alle Personen und Aufgaben sind erfunden.
"""

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import area_registry as ar
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "hausmanager"
SATURDAY = datetime(2026, 12, 19, 18, 0)

SAMPLE = {
    "persons": [
        {"name": "Alex", "calendars": ["calendar.beispiel"], "buffer": 15, "share": 80},
        {"name": "Kim", "child": True, "color": "#ff9800", "share": 50},
    ],
    "tasks": [
        {"name": "Beispiel Samstag", "rhythm": "weekly", "duration": 20, "weekday": "sat", "eligible": ["kim"]},
        {"name": "Beispiel Bedarf", "rhythm": "on_demand", "duration": 5, "then": ["beispiel_danach"]},
        {"name": "Beispiel danach", "rhythm": "on_demand", "duration": 10, "category": "Brot"},
    ],
}

CATALOG_TASK_KEYS = {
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
    "deadline_days",
    "day_calendar",
    "skip_calendar",
    "months",
    "rules",
    "own_duty",
    "point_weight",
    "thanks",
    "area",
    "trigger_hint",
    "icon",
    "start",
    "then",
    "then_wait",
    "active",
    "points",
    "last_done",
    "after",
    "open",
    "waiting",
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


async def _ws(client: Any, **msg: Any) -> dict[str, Any]:
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def _next_catalog(client: Any) -> dict[str, Any]:
    msg = await client.receive_json()
    assert msg["type"] == "event"
    return msg["event"]


async def test_catalog_subscription(hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory) -> None:
    client = await hass_ws_client(hass)
    ar.async_get(hass).async_create("Beispielraum")
    await _setup(hass, freezer)
    assert (await _ws(client, type="hausmanager/catalog/subscribe"))["success"]
    catalog = await _next_catalog(client)

    assert (catalog["loaded"], catalog["today"]) == (True, "2026-12-19")
    assert [t["id"] for t in catalog["tasks"]] == ["beispiel_bedarf", "beispiel_samstag", "beispiel_danach"]
    assert all(set(t) == CATALOG_TASK_KEYS for t in catalog["tasks"])
    saturday = next(t for t in catalog["tasks"] if t["id"] == "beispiel_samstag")
    assert (saturday["weekdays"], saturday["eligible"], saturday["points"], saturday["open"]) == ([5], ["kim"], 4, 1)
    follow = next(t for t in catalog["tasks"] if t["id"] == "beispiel_danach")
    assert (follow["after"], follow["category"]) == (["beispiel_bedarf"], "Brot")
    # Personen nur mit Name und Farbe: nie Anteile, Kalender, Puffer oder Stichworte
    assert catalog["persons"] == [
        {"id": "alex", "name": "Alex", "color": "#2196f3", "child": False},
        {"id": "kim", "name": "Kim", "color": "#ff9800", "child": True},
    ]
    text = str(catalog)
    assert "share" not in text and "buffer" not in text and "keyword" not in text and "calendar.beispiel" not in text
    # Kalender nur, wenn eine Aufgabe einen als Tagesfilter nutzt
    assert catalog["calendars"] == []
    assert {"id": "beispielraum", "name": "Beispielraum"} in catalog["areas"]

    # Jede Änderung schickt den neuen Stand
    await hass.services.async_call(DOMAIN, "set_task", {"task_id": "beispiel_samstag", "active": False}, blocking=True)
    catalog = await _next_catalog(client)
    assert next(t for t in catalog["tasks"] if t["id"] == "beispiel_samstag")["active"] is False


async def test_save_creates_and_changes_tasks(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data

    msg = await _ws(
        client,
        type="hausmanager/task/save",
        task={"name": " Beispiel neu ", "rhythm": "biweekly", "duration": 15, "weekday": 2, "week_parity": "odd"},
    )
    assert msg["success"] and msg["result"] == {"task_id": "beispiel_neu", "created": True}
    task = manager.tasks["beispiel_neu"]
    assert (task.name, task.rhythm, task.weekdays, task.week_parity) == ("Beispiel neu", "biweekly", [2], "odd")

    # Derselbe Name überschreibt nie eine vorhandene Aufgabe
    same = {"name": "Beispiel neu", "rhythm": "daily", "duration": 5}
    msg = await _ws(client, type="hausmanager/task/save", task=same)
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid")
    assert "gibt es schon" in msg["error"]["message"]
    assert manager.tasks["beispiel_neu"].rhythm == "biweekly"

    # Ändern, auch nur einzelne Felder; die ID bleibt beim Umbenennen
    msg = await _ws(
        client,
        type="hausmanager/task/save",
        task_id="beispiel_neu",
        task={"name": "Beispiel umbenannt", "then": ["beispiel_samstag"], "then_wait": None, "start": "2027-01-04"},
    )
    assert msg["result"] == {"task_id": "beispiel_neu", "created": False}
    task = manager.tasks["beispiel_neu"]
    assert (task.name, task.then, task.then_wait, task.start, task.duration) == (
        "Beispiel umbenannt",
        ["beispiel_samstag"],
        None,
        "2027-01-04",
        15,
    )

    # Fehler kommen als verständliche Meldung zurück, nichts wird geändert
    for task_id, data, text in (
        ("gibt_es_nicht", {"active": False}, "Unbekannte Aufgabe"),
        ("beispiel_neu", {"then": ["beispiel_neu"]}, "eigene Folgeaufgabe"),
        ("beispiel_neu", {"then": ["gibt_es_nicht"]}, "Unbekannte Folgeaufgabe"),
        ("beispiel_neu", {"eligible": ["niemand"]}, "Unbekannte Person"),
    ):
        msg = await _ws(client, type="hausmanager/task/save", task_id=task_id, task=data)
        assert msg["success"] is False and text in msg["error"]["message"], data
    assert manager.tasks["beispiel_neu"].then == ["beispiel_samstag"]
    assert "gibt_es_nicht" not in manager.tasks

    # Unbekannte Felder und falsche Werte lehnt schon das Schema ab
    msg = await _ws(client, type="hausmanager/task/save", task_id="beispiel_neu", task={"duration": 0})
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid_format")
    msg = await _ws(client, type="hausmanager/task/save", task_id="beispiel_neu", task={"share": 10})
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid_format")


async def test_remove_keeps_what_was_done(
    hass: HomeAssistant, hass_ws_client: Any, freezer: FrozenDateTimeFactory
) -> None:
    client = await hass_ws_client(hass)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    done = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_samstag")
    await hass.services.async_call(DOMAIN, "complete", {"occurrence_id": done.id, "person": "kim"}, blocking=True)
    await hass.services.async_call(DOMAIN, "trigger", {"task_id": "beispiel_samstag"}, blocking=True)
    assert manager.week_points("kim") == 4

    # Die Folgeaufgabe fällt auch aus der Kette der anderen
    assert (await _ws(client, type="hausmanager/task/remove", task_id="beispiel_danach"))["success"]
    assert manager.tasks["beispiel_bedarf"].then == []

    assert (await _ws(client, type="hausmanager/task/remove", task_id="beispiel_samstag"))["success"]
    left = [o for o in manager.occurrences.values() if o.task_id == "beispiel_samstag"]
    assert [o.id for o in left] == [done.id]  # nur das Erledigte bleibt
    assert manager.week_points("kim") == 4
    assert manager.persons["kim"].points == 4
    # Zurücknehmen geht dann nicht mehr: die Punkte bleiben
    with pytest.raises(Exception, match="gibt es nicht mehr"):
        await hass.services.async_call(DOMAIN, "undo", {"occurrence_id": done.id}, blocking=True)
    assert manager.persons["kim"].points == 4

    msg = await _ws(client, type="hausmanager/task/remove", task_id="beispiel_samstag")
    assert (msg["success"], msg["error"]["code"]) == (False, "invalid")


async def test_only_admins_maintain(
    hass: HomeAssistant,
    hass_ws_client: Any,
    hass_read_only_access_token: str,
    hass_read_only_user: Any,
    freezer: FrozenDateTimeFactory,
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data

    for msg in (
        {"type": "hausmanager/catalog/subscribe"},
        {"type": "hausmanager/task/save", "task": {"name": "Beispiel", "rhythm": "daily", "duration": 5}},
        {"type": "hausmanager/task/remove", "task_id": "beispiel_samstag"},
    ):
        result = await _ws(client, **msg)
        assert (result["success"], result["error"]["code"]) == (False, "unauthorized"), msg
    assert set(manager.tasks) == {"beispiel_samstag", "beispiel_bedarf", "beispiel_danach"}

    # Die Karte selbst geht weiter für alle
    assert (await _ws(client, type="hausmanager/board/subscribe"))["success"]

    # Personen und Katalog über Aktionen: nur Admins, Automationen (ohne Benutzer) immer
    user = Context(user_id=hass_read_only_user.id)
    for service, data in (
        ("set_task", {"task_id": "beispiel_samstag", "active": False}),
        ("remove_task", {"task_id": "beispiel_samstag"}),
        ("set_person", {"person_id": "kim", "share": 100}),
        ("remove_person", {"person_id": "kim"}),
        ("import_data", {"tasks": [{"name": "Beispiel", "rhythm": "daily", "duration": 5}]}),
        ("export_data", {}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, service, data, blocking=True, context=user, return_response=service == "export_data"
            )
    assert manager.tasks["beispiel_samstag"].active is True
    assert manager.persons["kim"].share == 50
    # Abhaken, Vorlieben usw. bleiben für alle
    occ = next(o for o in manager.occurrences.values() if o.task_id == "beispiel_samstag")
    await hass.services.async_call(DOMAIN, "skip", {"occurrence_id": occ.id}, blocking=True, context=user)
    await hass.services.async_call(DOMAIN, "set_task", {"task_id": "beispiel_samstag", "active": False}, blocking=True)
    assert manager.tasks["beispiel_samstag"].active is False


async def test_released_users_maintain(
    hass: HomeAssistant,
    hass_ws_client: Any,
    hass_read_only_access_token: str,
    hass_read_only_user: Any,
    hass_admin_user: Any,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Freigabe unter „Konfigurieren“: pflegen auf der Karte ja, Aktionen für Admins weiter nein."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    other = await hass_ws_client(hass, hass_read_only_access_token)
    third = await hass_ws_client(hass, hass_read_only_access_token)
    entry = await _setup(hass, freezer)
    manager = entry.runtime_data
    task = {"name": "Beispiel neu", "rhythm": "daily", "duration": 5}

    await client.send_json_auto_id({"type": "hausmanager/board/subscribe"})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["can_maintain"] is False

    # Zur Auswahl stehen nur Benutzer ohne Adminrechte
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    field = result["data_schema"].schema["maintain_users"]
    offered = {option["value"] for option in field.config["options"]}
    assert hass_read_only_user.id in offered
    assert hass_admin_user.id not in offered
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"auto_assign": False, "age_shares": "6:20", "maintain_users": [hass_read_only_user.id]}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()

    # Die offene Karte erfährt es ohne Neuladen
    assert (await client.receive_json())["event"]["can_maintain"] is True

    result = await _ws(other, type="hausmanager/task/save", task=task)
    assert result["success"], result
    assert "beispiel_neu" in manager.tasks
    assert (await _ws(other, type="hausmanager/task/save", task_id="beispiel_neu", task={"duration": 10}))["success"]
    assert manager.tasks["beispiel_neu"].duration == 10
    assert (await _ws(other, type="hausmanager/task/remove", task_id="beispiel_neu"))["success"]
    assert "beispiel_neu" not in manager.tasks
    assert (await _ws(other, type="hausmanager/catalog/subscribe"))["success"]

    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "remove_person",
            {"person_id": "kim"},
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )

    # Freigabe zurücknehmen wirkt sofort
    hass.config_entries.async_update_entry(entry, options={**entry.options, "maintain_users": []})
    await hass.async_block_till_done()
    result = await _ws(third, type="hausmanager/task/save", task=task)
    assert (result["success"], result["error"]["code"]) == (False, "unauthorized")
