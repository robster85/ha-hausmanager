"""Eingabeschemata für Personen und Aufgaben, gemeinsam für Aktionen und Websocket-Befehle."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.helpers import config_validation as cv

from .models import (
    MAX_BUFFER,
    MAX_DEADLINE_DAYS,
    MAX_LABEL,
    MAX_RULE_MINUTES,
    MAX_RULES,
    MAX_SHARE_OFFSET,
    MAX_THANKS,
    MAX_THEN_WAIT,
    POINT_WEIGHTS,
    PREFERENCES,
    RHYTHMS,
    RULE_EFFECTS,
    TIMES_OF_DAY,
    WEEK_PARITIES,
    WEEKDAYS,
)

_OPTIONAL_STR = vol.Any(None, cv.string)
_NUMBER = vol.Any(None, vol.Coerce(float))
_STATE = vol.Any(None, vol.All(vol.Any(cv.string, vol.Coerce(str)), vol.Length(max=255)))
RULE = vol.Schema(
    {
        vol.Required("effect"): vol.In(RULE_EFFECTS),
        vol.Required("entity"): cv.entity_id,
        vol.Optional("to"): _STATE,
        vol.Optional("from"): _STATE,
        vol.Optional("below"): _NUMBER,
        vol.Optional("above"): _NUMBER,
        vol.Optional("for_minutes"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_RULE_MINUTES))),
        vol.Optional("label"): vol.Any(None, vol.All(cv.string, vol.Length(max=MAX_LABEL))),
    }
)
_WEEKDAY = vol.Any(vol.In(WEEKDAYS), vol.All(vol.Coerce(int), vol.Range(min=0, max=6)))

PERSON_FIELDS = {
    vol.Optional("name"): cv.string,
    vol.Optional("child"): cv.boolean,
    vol.Optional("color"): vol.Match(r"^#[0-9a-fA-F]{6}$"),
    vol.Optional("person_entity"): vol.Any(None, cv.entity_domain("person")),
    vol.Optional("share"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("calendars"): vol.All(cv.ensure_list, [cv.entity_domain("calendar")]),
    vol.Optional("buffer"): vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_BUFFER)),
    vol.Optional("load_calendar"): vol.Any(None, cv.entity_domain("calendar")),
    vol.Optional("load_keywords"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("load_share"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("prefs"): {cv.string: vol.In(PREFERENCES)},
    vol.Optional("birthday"): vol.Any(None, cv.date),
    vol.Optional("share_offset"): vol.All(vol.Coerce(int), vol.Range(min=-MAX_SHARE_OFFSET, max=MAX_SHARE_OFFSET)),
    vol.Optional("show_points"): cv.boolean,
}

TASK_FIELDS = {
    vol.Optional("name"): cv.string,
    vol.Optional("rhythm"): vol.In(RHYTHMS),
    vol.Optional("duration"): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
    vol.Optional("category"): cv.string,
    # Ein Tag (wie bis Version 0.8) oder mehrere
    vol.Optional("weekday"): vol.Any(None, _WEEKDAY),
    vol.Optional("weekdays"): vol.All(cv.ensure_list, [_WEEKDAY]),
    vol.Optional("week_parity"): vol.Any(None, vol.In(WEEK_PARITIES)),
    vol.Optional("time_of_day"): vol.Any(None, vol.In(TIMES_OF_DAY)),
    vol.Optional("eligible"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("default_assignee"): _OPTIONAL_STR,
    vol.Optional("max_postpone_days"): vol.All(vol.Coerce(int), vol.Range(min=0, max=365)),
    vol.Optional("area"): _OPTIONAL_STR,
    vol.Optional("trigger_hint"): _OPTIONAL_STR,
    vol.Optional("icon"): vol.Any(None, "", cv.icon),
    vol.Optional("start"): vol.Any(None, cv.date),
    vol.Optional("then"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("then_wait"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_THEN_WAIT))),
    vol.Optional("deadline_days"): vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_DEADLINE_DAYS)),
    vol.Optional("day_calendar"): vol.Any(None, "", cv.entity_domain("calendar")),
    vol.Optional("own_duty"): cv.boolean,
    vol.Optional("point_weight"): vol.In(list(POINT_WEIGHTS)),
    vol.Optional("thanks"): vol.Any(None, vol.All(cv.string, vol.Length(max=MAX_THANKS))),
    vol.Optional("skip_calendar"): vol.Any(None, "", cv.entity_domain("calendar")),
    vol.Optional("months"): vol.All(cv.ensure_list, [vol.All(vol.Coerce(int), vol.Range(min=1, max=12))]),
    vol.Optional("rules"): vol.All(cv.ensure_list, vol.Length(max=MAX_RULES), [RULE]),
    vol.Optional("active"): cv.boolean,
}
