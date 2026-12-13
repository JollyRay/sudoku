"""Read and validate catalog imports before any database write."""

import json
from pathlib import Path

from django.core.exceptions import ValidationError

from bunker.models import Parameter, Scenario


def _object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторный JSON-ключ: {key}.")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Недопустимое JSON-значение: {value}.")


def load_catalog(path: Path) -> list[Parameter | Scenario]:
    """Validate the entire input, including duplicate natural keys and JSON types."""
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_object, parse_constant=_invalid_constant)
    if not isinstance(data, dict) or set(data) != {"parameters", "scenarios"}:
        raise ValueError("Ожидаются списки parameters и scenarios.")
    records = []
    for section, model, fields, key_fields in (
        ("parameters", Parameter, {"attribute_type", "name", "arguments", "weight"}, ("attribute_type", "name")),
        ("scenarios", Scenario, {"name", "template", "arguments", "weight"}, ("name",)),
    ):
        if not isinstance(data[section], list):
            raise ValueError(f"{section}: ожидается список.")
        seen = set()
        for index, values in enumerate(data[section], 1):
            label = f"{section}[{index}]"
            if not isinstance(values, dict) or set(values) != fields:
                raise ValueError(f"{label}: ожидаются поля {', '.join(sorted(fields))}.")
            if type(values["weight"]) is not int:
                raise ValueError(f"{label}: weight должен быть целым числом.")
            for field in fields - {"weight", "arguments"}:
                if not isinstance(values[field], str):
                    raise ValueError(f"{label}: {field} должен быть строкой.")
                values[field].encode("utf-8")
            record = model(**values)
            try:
                record.full_clean(validate_unique=False, validate_constraints=False)
                # Also reject invalid Unicode in nested select options before storing.
                json.dumps(values, ensure_ascii=False).encode("utf-8")
            except ValidationError as exc:
                raise ValueError(f"{label}: {'; '.join(exc.messages)}") from exc
            key = tuple(values[field] for field in key_fields)
            if key in seen:
                raise ValueError(f"{label}: повторный ключ {key}.")
            seen.add(key)
            records.append(record)
    return records
