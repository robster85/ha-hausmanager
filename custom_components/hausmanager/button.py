"""Ein Knopf pro „bei Bedarf“-Aufgabe, der sie für heute auslöst."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HausmanagerConfigEntry
from .entity import HausmanagerEntity
from .manager import HausmanagerManager, uid_trigger
from .models import ON_DEMAND


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HausmanagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities(
        TriggerButton(manager, t.id) for t in manager.tasks.values() if t.rhythm == ON_DEMAND and t.active
    )


class TriggerButton(HausmanagerEntity, ButtonEntity):
    _attr_icon = "mdi:bell-ring"

    def __init__(self, manager: HausmanagerManager, task_id: str) -> None:
        super().__init__(manager)
        self.task_id = task_id
        self._attr_name = manager.tasks[task_id].name
        self._attr_unique_id = uid_trigger(manager.entry.entry_id, task_id)

    async def async_added_to_hass(self) -> None:
        """Knöpfe haben keinen Zustand, der sich mit den Daten ändert."""

    async def async_press(self) -> None:
        await self.manager.async_trigger(self.task_id)
