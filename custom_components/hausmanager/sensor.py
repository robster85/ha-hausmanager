"""Punkte-Sensor pro Person, mit Level und Edelsteinen als Attributen."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HausmanagerConfigEntry
from .entity import HausmanagerEntity
from .manager import HausmanagerManager, uid_points
from .models import gem_name, level_for


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HausmanagerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    manager = entry.runtime_data
    async_add_entities(PointsSensor(manager, p.id) for p in manager.persons.values())


class PointsSensor(HausmanagerEntity, SensorEntity):
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "P"
    _attr_icon = "mdi:star-circle"

    def __init__(self, manager: HausmanagerManager, person_id: str) -> None:
        super().__init__(manager)
        self.person_id = person_id
        self._attr_name = f"{manager.persons[person_id].name} Punkte"
        self._attr_unique_id = uid_points(manager.entry.entry_id, person_id)

    @property
    def available(self) -> bool:
        return self.person_id in self.manager.persons

    @property
    def native_value(self) -> int | None:
        person = self.manager.persons.get(self.person_id)
        return person.points if person else None

    @property
    def extra_state_attributes(self) -> dict:
        person = self.manager.persons.get(self.person_id)
        if person is None:
            return {}
        return {
            "person": person.id,
            "child": person.child,
            "color": person.color,
            "person_entity": person.person_entity,
            "level": level_for(person.points),
            "week_points": self.manager.week_points(person.id),
            "gems": person.gems,
            "gem_list": [gem_name(i) for i in range(person.gems)],
        }
