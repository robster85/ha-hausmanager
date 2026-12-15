"""Übersetzungen und Aktionsbeschreibungen passen zueinander."""

import json
from pathlib import Path

import yaml

BASE = Path(__file__).parents[1] / "custom_components" / "hausmanager"


def _load(name: str) -> dict:
    return json.loads((BASE / name).read_text(encoding="utf-8"))


def _paths(node: object, prefix: str = "") -> set[str]:
    if isinstance(node, dict):
        return set().union(*(_paths(value, f"{prefix}/{key}") for key, value in node.items())) or {prefix}
    return {prefix}


def test_english_translation_matches_strings() -> None:
    assert _load("translations/en.json") == _load("strings.json")


def test_german_translation_is_complete() -> None:
    assert _paths(_load("translations/de.json")) == _paths(_load("strings.json"))


def test_every_action_and_field_is_described() -> None:
    services = yaml.safe_load((BASE / "services.yaml").read_text(encoding="utf-8"))
    strings = _load("strings.json")["services"]
    assert set(services) == set(strings)
    for name, spec in services.items():
        fields = set((spec or {}).get("fields") or {})
        assert fields == set(strings[name].get("fields", {})), name
