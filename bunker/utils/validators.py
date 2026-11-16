"""Catalog input validation shared by model saves, Django Admin and data loading.

Generation consumes these already validated records and does not call this module.
Bulk ORM writes bypass model.save(); importers must validate each record first.
"""

import re
from string import Formatter

from django.core.exceptions import ValidationError

ATTRIBUTE_TEMPLATE_LIMIT = 2000
ATTRIBUTE_RESULT_LIMIT = 4000
SCENARIO_TEMPLATE_LIMIT = 10000
SCENARIO_RESULT_LIMIT = 20000
_TOKENS = re.compile(r"{{|}}|{([^{}]*)}|[{}]")


def _invalid(message: str) -> ValidationError:
    return ValidationError(message, code="invalid_template")


def validate_unicode(value: str) -> None:
    """Reject lone surrogates before catalog text reaches UTF-8 transports."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise _invalid("Текст содержит некорректные Unicode-символы.") from exc


def _range_length(field: str, gap: dict) -> int:
    if set(gap) != {"gap_type", "min", "max"}:
        raise _invalid(f"{field}: range требует только gap_type, min и max.")
    if type(gap["min"]) is not int or type(gap["max"]) is not int:
        raise _invalid(f"{field}: границы диапазона должны быть целыми числами.")
    if gap["min"] > gap["max"]:
        raise _invalid(f"{field}: min не может превышать max.")
    return max(len(str(gap["min"])), len(str(gap["max"])))


def _select_length(field: str, gap: dict) -> int:
    if set(gap) != {"gap_type", "args"}:
        raise _invalid(f"{field}: select требует только gap_type и args.")
    options = gap["args"]
    if not isinstance(options, list) or not options:
        raise _invalid(f"{field}: args должен быть непустым списком.")
    if any(type(option) not in (str, int) for option in options):
        raise _invalid(f"{field}: варианты должны быть строками или целыми числами.")
    for option in options:
        validate_unicode(option)
    return max(len(str(option)) for option in options)


_GAP_VALIDATORS = {"range": _range_length, "select": _select_length}


def validate_template(
    template: str,
    arguments: dict,
    *,
    max_length: int = SCENARIO_TEMPLATE_LIMIT,
    max_rendered_length: int = SCENARIO_RESULT_LIMIT,
) -> None:
    """Validate placeholders, gap schemas and the maximum possible output size."""
    if not isinstance(template, str) or not template.strip():
        raise _invalid("Шаблон должен быть непустой строкой.")
    validate_unicode(template)
    if len(template) > max_length:
        raise _invalid(f"Шаблон не должен превышать {max_length} символов.")
    if not isinstance(arguments, dict):
        raise _invalid("Аргументы должны быть JSON-объектом, а не строкой или списком.")

    fields = set()
    for token in _TOKENS.finditer(template):
        if token.group() in ("{{", "}}"):
            continue
        name = token.group(1)
        if name is None or not name.isidentifier():
            raise _invalid("Разрешены только именованные пропуски {field_name} и скобки {{, }}.")
        fields.add(name)
    if fields != set(arguments):
        raise _invalid("Ключи arguments должны точно совпадать с именами пропусков.")

    lengths = {}
    for field, gap in arguments.items():
        if not isinstance(gap, dict):
            raise _invalid(f"{field}: описание пропуска должно быть объектом.")
        kind = gap.get("gap_type")
        if not isinstance(kind, str) or kind not in _GAP_VALIDATORS:
            raise _invalid(f"{field}: допустимы gap_type range и select.")
        try:
            lengths[field] = _GAP_VALIDATORS[kind](field, gap)
        except (ValueError, OverflowError) as exc:
            raise _invalid(f"{field}: слишком большое числовое значение.") from exc
    size = sum(
        len(literal) + (lengths[field] if field is not None else 0)
        for literal, field, _, _ in Formatter().parse(template)
    )
    if size > max_rendered_length:
        raise _invalid(f"Готовая строка может превышать {max_rendered_length} символов.")
