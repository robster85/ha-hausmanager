"""To-do-Listen: eine pro Person plus eine Familienliste für nicht Zugeteiltes."""

from __future__ import annotations

from datetime import date

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HausmanagerConfigEntry
from .const import FAMILY_LIST_NAME
from .entity import HausmanagerEntity
from .manager import HausmanagerError, HausmanagerManager, uid_todo
from .models import DONE, OPEN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HausmanagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    entities = [HausmanagerTodoList(manager, p.id, p.name) for p in manager.persons.values()]
    entities.append(HausmanagerTodoList(manager, None, FAMILY_LIST_NAME))
    async_add_entities(entities)


class HausmanagerTodoList(HausmanagerEntity, TodoListEntity):
    """Die heutigen und überfälligen Aufgaben einer Person (oder der Familie)."""

    _attr_supported_features = TodoListEntityFeature.UPDATE_TODO_ITEM

    def __init__(self, manager: HausmanagerManager, person_id: str | None, name: str) -> None:
        super().__init__(manager)
        self.person_id = person_id
        self._attr_name = name
        self._attr_unique_id = uid_todo(manager.entry.entry_id, person_id)
        self._attr_icon = "mdi:account-check" if person_id else "mdi:home-heart"

    @property
    def todo_items(self) -> list[TodoItem]:
        items = []
        for occ in self.manager.items_for(self.person_id):
            task = self.manager.tasks[occ.task_id]
            items.append(
                TodoItem(
                    uid=occ.id,
                    summary=task.name,
                    status=TodoItemStatus.COMPLETED if occ.status == DONE else TodoItemStatus.NEEDS_ACTION,
                    due=date.fromisoformat(occ.due),
                    description=(
                        f"{task.category} · {self.manager.minutes_of(occ)} min"
                        f" · {self.manager.occurrence_points(task, occ)} P"
                    ),
                )
            )
        return items

    @property
    def extra_state_attributes(self) -> dict:
        return {"person": self.person_id}

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Abhaken und Rückgängig. Andere Änderungen laufen über die Aktionen."""
        try:
            occ = self.manager.get_occurrence(item.uid)
            if item.status == TodoItemStatus.COMPLETED and occ.status == OPEN:
                await self.manager.async_complete(occ.id, self.person_id)
            elif item.status == TodoItemStatus.NEEDS_ACTION and occ.status == DONE:
                await self.manager.async_undo(occ.id)
        except HausmanagerError as err:
            raise ServiceValidationError(str(err)) from err
