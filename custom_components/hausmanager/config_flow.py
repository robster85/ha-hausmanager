"""Einrichtung und Pflege über die Oberfläche.

Einrichten: ein Klick, keine Eingaben. Danach unter „Konfigurieren“ Personen
und Aufgaben anlegen, ändern und entfernen.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector as sel
from homeassistant.util import slugify

from .const import (
    CONF_AGE_SHARES,
    CONF_AUTO_ASSIGN,
    CONF_HOUSEHOLD_ENTITY,
    CONF_HOUSEHOLD_STATE,
    CONF_MAINTAIN_USERS,
    DOMAIN,
)
from .manager import HausmanagerError, HausmanagerManager
from .models import (
    DEFAULT_CATEGORY,
    DEFAULT_COLOR,
    MAX_BUFFER,
    MAX_DEADLINE_DAYS,
    MAX_SHARE_OFFSET,
    MAX_THANKS,
    MAX_THEN_WAIT,
    POINT_WEIGHTS,
    RHYTHMS,
    TIMES_OF_DAY,
    WEEK_PARITIES,
    WEEKDAYS,
    WEEKLY,
    WEIGHT_FULL,
    Person,
    Task,
    format_age_shares,
    parse_age_shares,
)

MENU = ["person_add", "person_edit", "person_remove", "task_add", "task_edit", "task_remove", "settings"]


class HausmanagerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Hausmanager", data={})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HausmanagerOptionsFlow()


# ------------------------------------------------------------------- Helfer


def _suggest(value: Any) -> dict[str, Any] | None:
    """Vorbelegung, die man auch leeren kann (anders als `default`)."""
    return None if value in (None, "", []) else {"suggested_value": value}


def _hex_to_rgb(value: str) -> list[int]:
    return [int(value[i : i + 2], 16) for i in (1, 3, 5)]


def _rgb_to_hex(value: list[int] | None) -> str:
    if not value:
        return DEFAULT_COLOR
    return "#" + "".join(f"{max(0, min(255, int(c))):02x}" for c in value)


def _select(options: list[str] | tuple[str, ...], translation_key: str) -> sel.SelectSelector:
    return sel.SelectSelector(
        sel.SelectSelectorConfig(
            options=list(options),
            translation_key=translation_key,
            mode=sel.SelectSelectorMode.DROPDOWN,
        )
    )


def _person_options(manager: HausmanagerManager) -> list[sel.SelectOptionDict]:
    persons = sorted(manager.persons.values(), key=lambda p: p.name.lower())
    return [sel.SelectOptionDict(value=p.id, label=p.name) for p in persons]


def _task_options(manager: HausmanagerManager) -> list[sel.SelectOptionDict]:
    tasks = sorted(manager.tasks.values(), key=lambda t: (t.category.lower(), t.name.lower()))
    return [sel.SelectOptionDict(value=t.id, label=f"{t.name} ({t.category})") for t in tasks]


def _pick(options: list[sel.SelectOptionDict], key: str) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(key): sel.SelectSelector(
                sel.SelectSelectorConfig(options=options, mode=sel.SelectSelectorMode.DROPDOWN)
            )
        }
    )


def _person_schema(current: Person | None) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("name", default=current.name if current else vol.UNDEFINED): sel.TextSelector(),
            vol.Required("child", default=current.child if current else False): sel.BooleanSelector(),
            vol.Required(
                "color", default=_hex_to_rgb(current.color if current else DEFAULT_COLOR)
            ): sel.ColorRGBSelector(),
            vol.Optional(
                "person_entity", description=_suggest(current.person_entity if current else None)
            ): sel.EntitySelector(sel.EntitySelectorConfig(domain="person")),
            vol.Required("share", default=current.share if current else 100): _percent(),
            vol.Optional("calendars", description=_suggest(current.calendars if current else None)): sel.EntitySelector(
                sel.EntitySelectorConfig(domain="calendar", multiple=True)
            ),
            vol.Required("buffer", default=current.buffer if current else 0): sel.NumberSelector(
                sel.NumberSelectorConfig(
                    min=0, max=MAX_BUFFER, step=5, unit_of_measurement="min", mode=sel.NumberSelectorMode.BOX
                )
            ),
            vol.Optional(
                "load_calendar", description=_suggest(current.load_calendar if current else None)
            ): sel.EntitySelector(sel.EntitySelectorConfig(domain="calendar")),
            vol.Optional(
                "load_keywords", description=_suggest(current.load_keywords if current else None)
            ): sel.TextSelector(sel.TextSelectorConfig(multiple=True)),
            vol.Required("load_share", default=current.load_share if current else 100): _percent(),
            vol.Optional("birthday", description=_suggest(current.birthday if current else None)): sel.DateSelector(),
            vol.Required("share_offset", default=current.share_offset if current else 0): sel.NumberSelector(
                sel.NumberSelectorConfig(
                    min=-MAX_SHARE_OFFSET, max=MAX_SHARE_OFFSET, step=5, mode=sel.NumberSelectorMode.BOX
                )
            ),
            vol.Required("show_points", default=current.show_points if current else True): sel.BooleanSelector(),
        }
    )


def _percent() -> sel.NumberSelector:
    return sel.NumberSelector(
        sel.NumberSelectorConfig(min=0, max=100, step=5, unit_of_measurement="%", mode=sel.NumberSelectorMode.BOX)
    )


def _person_from_form(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": user_input["name"].strip(),
        "child": bool(user_input.get("child", False)),
        "color": _rgb_to_hex(user_input.get("color")),
        "person_entity": user_input.get("person_entity") or None,
        "share": int(user_input.get("share", 100)),
        "calendars": list(user_input.get("calendars") or []),
        "buffer": int(user_input.get("buffer", 0)),
        "load_calendar": user_input.get("load_calendar") or None,
        "load_keywords": [k.strip() for k in user_input.get("load_keywords") or [] if k.strip()],
        "load_share": int(user_input.get("load_share", 100)),
        "birthday": user_input.get("birthday") or None,
        "share_offset": int(user_input.get("share_offset") or 0),
        "show_points": bool(user_input.get("show_points", True)),
    }


def _task_schema(manager: HausmanagerManager, current: Task | None) -> vol.Schema:
    c = current
    persons = _person_options(manager)
    weekdays = [WEEKDAYS[d] for d in c.weekdays] if c else None
    return vol.Schema(
        {
            vol.Required("name", default=c.name if c else vol.UNDEFINED): sel.TextSelector(),
            vol.Required("category", default=c.category if c else DEFAULT_CATEGORY): sel.TextSelector(),
            vol.Required("rhythm", default=c.rhythm if c else WEEKLY): _select(RHYTHMS, "rhythm"),
            vol.Required("duration", default=c.duration if c else 10): sel.NumberSelector(
                sel.NumberSelectorConfig(
                    min=1, max=1440, step=1, unit_of_measurement="min", mode=sel.NumberSelectorMode.BOX
                )
            ),
            vol.Optional("weekdays", description=_suggest(weekdays)): sel.SelectSelector(
                sel.SelectSelectorConfig(
                    options=list(WEEKDAYS),
                    translation_key="weekday",
                    multiple=True,
                    mode=sel.SelectSelectorMode.LIST,
                )
            ),
            vol.Optional("week_parity", description=_suggest(c.week_parity if c else None)): _select(
                WEEK_PARITIES, "week_parity"
            ),
            vol.Optional("time_of_day", description=_suggest(c.time_of_day if c else None)): _select(
                TIMES_OF_DAY, "time_of_day"
            ),
            vol.Optional("eligible", description=_suggest(c.eligible if c else None)): sel.SelectSelector(
                sel.SelectSelectorConfig(options=persons, multiple=True, mode=sel.SelectSelectorMode.LIST)
            ),
            vol.Optional(
                "default_assignee", description=_suggest(c.default_assignee if c else None)
            ): sel.SelectSelector(sel.SelectSelectorConfig(options=persons, mode=sel.SelectSelectorMode.DROPDOWN)),
            vol.Required("max_postpone_days", default=c.max_postpone_days if c else 3): sel.NumberSelector(
                sel.NumberSelectorConfig(min=0, max=365, step=1, mode=sel.NumberSelectorMode.BOX)
            ),
            vol.Required("deadline_days", default=c.deadline_days if c else 0): sel.NumberSelector(
                sel.NumberSelectorConfig(min=0, max=MAX_DEADLINE_DAYS, step=1, mode=sel.NumberSelectorMode.BOX)
            ),
            vol.Optional("day_calendar", description=_suggest(c.day_calendar if c else None)): sel.EntitySelector(
                sel.EntitySelectorConfig(domain="calendar")
            ),
            vol.Required("own_duty", default=c.own_duty if c else False): sel.BooleanSelector(),
            vol.Required("point_weight", default=c.point_weight if c else WEIGHT_FULL): _select(
                list(POINT_WEIGHTS), "point_weight"
            ),
            vol.Optional("thanks", description=_suggest(c.thanks if c else None)): sel.TextSelector(),
            vol.Optional("area", description=_suggest(c.area if c else None)): sel.AreaSelector(),
            vol.Optional("trigger_hint", description=_suggest(c.trigger_hint if c else None)): sel.TextSelector(),
            vol.Optional("icon", description=_suggest(c.icon if c else None)): sel.IconSelector(),
            vol.Optional("start", description=_suggest(c.start if c else None)): sel.DateSelector(),
            vol.Optional("then", description=_suggest(c.then if c else None)): sel.SelectSelector(
                sel.SelectSelectorConfig(
                    options=[o for o in _task_options(manager) if not c or o["value"] != c.id],
                    multiple=True,
                    mode=sel.SelectSelectorMode.DROPDOWN,
                )
            ),
            # Leer: die Folgeaufgaben warten, bis ein Auslöser sie freigibt
            vol.Optional("then_wait", description=_suggest(c.then_wait if c else 0)): sel.NumberSelector(
                sel.NumberSelectorConfig(
                    min=0, max=MAX_THEN_WAIT, step=1, unit_of_measurement="min", mode=sel.NumberSelectorMode.BOX
                )
            ),
            vol.Required("active", default=c.active if c else True): sel.BooleanSelector(),
        }
    )


def _task_from_form(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": user_input["name"].strip(),
        "category": user_input["category"].strip() or DEFAULT_CATEGORY,
        "rhythm": user_input["rhythm"],
        "duration": int(user_input["duration"]),
        "weekdays": list(user_input.get("weekdays") or []),
        "week_parity": user_input.get("week_parity") or None,
        "time_of_day": user_input.get("time_of_day") or None,
        "eligible": list(user_input.get("eligible") or []),
        "default_assignee": user_input.get("default_assignee") or None,
        "max_postpone_days": int(user_input["max_postpone_days"]),
        "deadline_days": int(user_input.get("deadline_days") or 0),
        "day_calendar": user_input.get("day_calendar") or None,
        "own_duty": bool(user_input.get("own_duty", False)),
        "point_weight": user_input.get("point_weight") or WEIGHT_FULL,
        "thanks": (user_input.get("thanks") or "").strip()[:MAX_THANKS] or None,
        "area": user_input.get("area") or None,
        "trigger_hint": (user_input.get("trigger_hint") or "").strip() or None,
        "icon": user_input.get("icon") or None,
        "start": user_input.get("start") or None,
        "then": list(user_input.get("then") or []),
        # Leer heißt: warten, bis ein Auslöser kommt. Ohne Folgeaufgaben spielt die Wartezeit keine Rolle
        "then_wait": int(user_input["then_wait"])
        if user_input.get("then_wait") is not None
        else (None if user_input.get("then") else 0),
        "active": bool(user_input.get("active", True)),
    }


# -------------------------------------------------------------- Pflege-Dialog


class HausmanagerOptionsFlow(OptionsFlow):
    """Menü „Konfigurieren“: Personen und Aufgaben pflegen."""

    def __init__(self) -> None:
        self._selected: str | None = None

    @property
    def _manager(self) -> HausmanagerManager:
        return self.config_entry.runtime_data

    def _loaded(self) -> bool:
        return self.config_entry.state is ConfigEntryState.LOADED

    def _finish(self) -> ConfigFlowResult:
        # Die Daten liegen im Speicher der Integration, die Optionen bleiben unverändert.
        return self.async_create_entry(data=dict(self.config_entry.options))

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._loaded():
            return self.async_abort(reason="not_loaded")
        return self.async_show_menu(step_id="init", menu_options=MENU)

    # Personen ----------------------------------------------------------------

    async def async_step_person_add(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._person_form("person_add", user_input, None)

    async def async_step_person_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._manager.persons:
            return self.async_abort(reason="no_persons")
        if user_input is not None:
            self._selected = user_input["person_id"]
            return await self.async_step_person_form()
        return self.async_show_form(
            step_id="person_edit", data_schema=_pick(_person_options(self._manager), "person_id")
        )

    async def async_step_person_form(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._person_form("person_form", user_input, self._selected)

    async def _person_form(
        self, step_id: str, user_input: dict[str, Any] | None, person_id: str | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            data = _person_from_form(user_input)
            if person_id:
                data["id"] = person_id
            elif data["name"] and self._manager.persons.get(slugify(data["name"])):
                errors["base"] = "person_exists"
            if not errors:
                try:
                    await self._manager.async_set_person(data)
                except HausmanagerError as err:
                    errors["base"] = "invalid"
                    placeholders["error"] = str(err)
                else:
                    return self._finish()
        current = self._manager.persons.get(person_id) if person_id else None
        return self.async_show_form(
            step_id=step_id,
            data_schema=_person_schema(current),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_person_remove(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._manager.persons:
            return self.async_abort(reason="no_persons")
        if user_input is not None:
            await self._manager.async_remove_person(user_input["person_id"])
            return self._finish()
        return self.async_show_form(
            step_id="person_remove", data_schema=_pick(_person_options(self._manager), "person_id")
        )

    # Aufgaben ----------------------------------------------------------------

    async def async_step_task_add(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._task_form("task_add", user_input, None)

    async def async_step_task_edit(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._manager.tasks:
            return self.async_abort(reason="no_tasks")
        if user_input is not None:
            self._selected = user_input["task_id"]
            return await self.async_step_task_form()
        return self.async_show_form(step_id="task_edit", data_schema=_pick(_task_options(self._manager), "task_id"))

    async def async_step_task_form(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._task_form("task_form", user_input, self._selected)

    async def _task_form(
        self, step_id: str, user_input: dict[str, Any] | None, task_id: str | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        if user_input is not None:
            data = _task_from_form(user_input)
            if task_id:
                data["id"] = task_id
            elif data["name"] and self._manager.tasks.get(slugify(data["name"])):
                errors["base"] = "task_exists"
            if not errors:
                try:
                    await self._manager.async_set_task(data)
                except HausmanagerError as err:
                    errors["base"] = "invalid"
                    placeholders["error"] = str(err)
                else:
                    return self._finish()
        current = self._manager.tasks.get(task_id) if task_id else None
        return self.async_show_form(
            step_id=step_id,
            data_schema=_task_schema(self._manager, current),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_task_remove(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._manager.tasks:
            return self.async_abort(reason="no_tasks")
        if user_input is not None:
            await self._manager.async_remove_task(user_input["task_id"])
            return self._finish()
        return self.async_show_form(step_id="task_remove", data_schema=_pick(_task_options(self._manager), "task_id"))

    # Einstellungen -----------------------------------------------------------

    async def _maintain_options(self) -> list[sel.SelectOptionDict]:
        """Benutzer ohne Adminrechte. Admins dürfen ohnehin pflegen."""
        users = [
            u
            for u in await self.hass.auth.async_get_users()
            if u.is_active and not u.system_generated and not u.is_admin
        ]
        return [
            sel.SelectOptionDict(value=u.id, label=u.name or u.id)
            for u in sorted(users, key=lambda u: (u.name or "").casefold())
        ]

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"error": ""}
        users = await self._maintain_options()
        if user_input is not None:
            table = None
            try:
                table = parse_age_shares(user_input.get(CONF_AGE_SHARES) or "")
            except ValueError as err:
                errors[CONF_AGE_SHARES] = "invalid"
                placeholders["error"] = str(err)
            household_entity = user_input.get(CONF_HOUSEHOLD_ENTITY) or None
            household_state = str(user_input.get(CONF_HOUSEHOLD_STATE) or "").strip() or None
            if bool(household_entity) != bool(household_state):
                errors[CONF_HOUSEHOLD_STATE] = "household"
            if not errors:
                # Erlebnisse als Belohnung gibt es nicht mehr: ältere Einträge fallen beim Speichern weg
                options = {k: v for k, v in self.config_entry.options.items() if k != "experiences"}
                return self.async_create_entry(
                    data={
                        **options,
                        CONF_AUTO_ASSIGN: bool(user_input[CONF_AUTO_ASSIGN]),
                        CONF_AGE_SHARES: format_age_shares(table),
                        CONF_HOUSEHOLD_ENTITY: household_entity,
                        CONF_HOUSEHOLD_STATE: household_state,
                        CONF_MAINTAIN_USERS: list(user_input.get(CONF_MAINTAIN_USERS) or []),
                    }
                )
        manager = self._manager
        known = {u["value"] for u in users}
        maintain = [u for u in self.config_entry.options.get(CONF_MAINTAIN_USERS) or [] if u in known]
        schema = vol.Schema(
            {
                vol.Required(CONF_AUTO_ASSIGN, default=manager.auto_assign): sel.BooleanSelector(),
                vol.Required(CONF_AGE_SHARES, default=format_age_shares(manager.age_shares)): sel.TextSelector(),
                vol.Optional(
                    CONF_HOUSEHOLD_ENTITY, description=_suggest(self.config_entry.options.get(CONF_HOUSEHOLD_ENTITY))
                ): sel.EntitySelector(),
                vol.Optional(
                    CONF_HOUSEHOLD_STATE, description=_suggest(self.config_entry.options.get(CONF_HOUSEHOLD_STATE))
                ): sel.TextSelector(),
                vol.Optional(CONF_MAINTAIN_USERS, description=_suggest(maintain)): sel.SelectSelector(
                    sel.SelectSelectorConfig(options=users, multiple=True, mode=sel.SelectSelectorMode.LIST)
                ),
            }
        )
        return self.async_show_form(
            step_id="settings", data_schema=schema, errors=errors, description_placeholders=placeholders
        )
