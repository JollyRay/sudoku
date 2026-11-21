"""Weighted catalog selection and deterministic, injectable template rendering."""

from itertools import groupby
from operator import attrgetter
from random import Random
from typing import TypedDict, TypeVar

from bunker.models import Parameter, Scenario
from bunker.utils.enums import CharacterAttributeType
from bunker.utils.exceptions import GenerationError
from bunker.utils.types import GeneratedCharacter


class GeneratedScenario(TypedDict):
    """Ready-to-store scenario data, independent of the template catalog."""

    template_id: int
    name: str
    text: str


def _range_value(gap: dict, rng: Random) -> int:
    return rng.randint(gap["min"], gap["max"])


def _select_value(gap: dict, rng: Random) -> str | int:
    return rng.choice(gap["args"])


_GAP_HANDLERS = {"range": _range_value, "select": _select_value}


def render_template(
    template: str,
    arguments: dict,
    *,
    rng: Random | None = None,
) -> str:
    """Render a catalog template already validated when saving it to the database."""
    rng = rng if rng is not None else Random()
    values = {field: _GAP_HANDLERS[gap["gap_type"]](gap, rng) for field, gap in arguments.items()}
    return template.format_map(values)


_BunkerCatalogEntry = TypeVar("_BunkerCatalogEntry", Parameter, Scenario)


def _choose(candidates: list[_BunkerCatalogEntry], rng: Random, label: str) -> _BunkerCatalogEntry:
    if not candidates:
        raise GenerationError("NO_CANDIDATES", f"Нет шаблонов с положительным весом: {label}.")
    return rng.choices(candidates, weights=[item.weight for item in candidates], k=1)[0]


def _render_attribute(parameter: Parameter, rng: Random) -> str:
    return render_template(
        parameter.name,
        parameter.arguments,
        rng=rng,
    )


def generate_attribute(attribute_type: CharacterAttributeType | str, *, rng: Random | None = None) -> str:
    """Return a formatted attribute selected proportionally to its positive weight."""
    try:
        kind = CharacterAttributeType(attribute_type)
    except (TypeError, ValueError) as exc:
        raise GenerationError("INVALID_ATTRIBUTE_TYPE", "Неизвестный тип атрибута.") from exc
    rng = rng if rng is not None else Random()
    candidates = list(Parameter.objects.filter(attribute_type=kind, weight__gt=0))
    return _render_attribute(_choose(candidates, rng, kind.label), rng)


def _render_abilities(candidates: list[Parameter], rng: Random) -> list[str]:
    remaining = list(candidates)
    values = []
    while remaining and len(values) < 2:
        candidate = _choose(remaining, rng, CharacterAttributeType.ABILITY.label)
        remaining.remove(candidate)
        value = _render_attribute(candidate, rng)
        if value not in values:
            values.append(value)
    if len(values) != 2:
        raise GenerationError("NO_CANDIDATES", "Для персонажа нужны две разные возможности с положительным весом.")
    return values


def generate_abilities(*, rng: Random | None = None) -> list[str]:
    """Draw two distinct abilities by weight, without reusing a catalog template."""
    candidates = list(Parameter.objects.filter(attribute_type=CharacterAttributeType.ABILITY, weight__gt=0))
    return _render_abilities(candidates, rng if rng is not None else Random())


def generate_character(*, rng: Random | None = None) -> GeneratedCharacter:
    """Generate ten characteristics and two abilities with one catalog query."""
    rng = rng if rng is not None else Random()
    # groupby needs adjacent rows of the same type; no ordering within a type is needed.
    candidates = Parameter.objects.filter(weight__gt=0).order_by("attribute_type")
    grouped = {kind: list(rows) for kind, rows in groupby(candidates, key=attrgetter("attribute_type"))}
    return {
        "attributes": {
            kind.value: _render_attribute(_choose(grouped.get(kind, []), rng, kind.label), rng)
            for kind in CharacterAttributeType.primary_types()
        },
        "abilities": _render_abilities(grouped.get(CharacterAttributeType.ABILITY, []), rng),
    }


def generate_scenario(*, rng: Random | None = None) -> GeneratedScenario:
    """Return a ready scenario selected using the same weighted rules as attributes."""
    rng = rng if rng is not None else Random()
    scenario = _choose(list(Scenario.objects.filter(weight__gt=0)), rng, "Сценарий")
    return {
        "template_id": scenario.pk,
        "name": scenario.name,
        "text": render_template(scenario.template, scenario.arguments, rng=rng),
    }
