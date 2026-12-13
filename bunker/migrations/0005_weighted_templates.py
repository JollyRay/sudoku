"""Preserve legacy attributes while adopting the v1 template schema.

The conversion/validation rules are frozen here so later runtime changes cannot
alter historical migrations. Deleted tag assignments require the DB backup to
restore; reversing this migration restores the schema, not those assignments.
"""

import json
import re
from string import Formatter

from django.core.validators import MaxLengthValidator
from django.db import migrations, models

TYPE_MAP = dict(
    zip(
        "lytphefiba",
        (
            "living_creature",
            "physique",
            "trait",
            "profession",
            "health",
            "enthusiasm",
            "fear",
            "inventory",
            "backpack",
            "additional_information",
        ),
    )
)
CHOICES = [
    ("living_creature", "Живое существо"),
    ("physique", "Телосложение"),
    ("trait", "Черта характера"),
    ("profession", "Профессия"),
    ("health", "Здоровье"),
    ("enthusiasm", "Увлечение"),
    ("fear", "Страх"),
    ("inventory", "Инвентарь"),
    ("backpack", "Рюкзак"),
    ("additional_information", "Дополнительная информация"),
]


def convert_arguments(raw):
    if raw is None:
        raw = {}
    elif isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ValueError("arguments must be an object")
    result = {}
    for field, gap in raw.items():
        if not isinstance(field, str) or not field.isidentifier() or not isinstance(gap, dict):
            raise ValueError("invalid gap")
        if set(gap) == {"min_value", "max_value"}:
            gap = {"gap_type": "range", "min": gap["min_value"], "max": gap["max_value"]}
        elif set(gap) == {"choices"}:
            gap = {"gap_type": "select", "args": gap["choices"]}
        if gap.get("gap_type") == "range":
            if (
                set(gap) != {"gap_type", "min", "max"}
                or any(type(gap[k]) is not int for k in ("min", "max"))
                or gap["min"] > gap["max"]
            ):
                raise ValueError("invalid range")
        elif gap.get("gap_type") == "select":
            if (
                set(gap) != {"gap_type", "args"}
                or not isinstance(gap["args"], list)
                or not gap["args"]
                or any(type(v) not in (str, int) for v in gap["args"])
            ):
                raise ValueError("invalid select")
        else:
            raise ValueError("unknown gap type")
        result[field] = gap
    return result


def validate_legacy(apps, schema_editor):
    Parameter = apps.get_model("bunker", "Parameter")
    invalid = []
    for row in Parameter.objects.using(schema_editor.connection.alias).all().iterator():
        try:
            if row.column_type not in TYPE_MAP or row.weight < 0 or row.weight > 2147483647:
                raise ValueError("invalid type or weight")
            if not row.title.strip() or len(row.title) > 2000:
                raise ValueError("invalid title")
            arguments = convert_arguments(row.extra_param)
            json.dumps([row.title, arguments], ensure_ascii=False).encode("utf-8")
            fields = set()
            for match in re.finditer(r"{{|}}|{([^{}]*)}|[{}]", row.title):
                if match.group() in ("{{", "}}"):
                    continue
                field = match.group(1)
                if field is None or not field.isidentifier():
                    raise ValueError("invalid placeholder")
                fields.add(field)
            if fields != set(arguments):
                raise ValueError("placeholder mismatch")
            lengths = {}
            for field, gap in arguments.items():
                values = [gap["min"], gap["max"]] if gap["gap_type"] == "range" else gap["args"]
                lengths[field] = max(len(str(value)) for value in values)
            size = sum(
                len(literal) + (lengths[field] if field is not None else 0)
                for literal, field, _, _ in Formatter().parse(row.title)
            )
            if size > 4000:
                raise ValueError("rendered text too long")
        except (TypeError, ValueError, KeyError, OverflowError):
            invalid.append(row.pk)
    if invalid:
        raise ValueError(
            f"Invalid legacy bunker Parameter ids: {invalid}. Fix these rows on a DB copy before migrating."
        )


def forwards(apps, schema_editor):
    Parameter = apps.get_model("bunker", "Parameter")
    rows = Parameter.objects.using(schema_editor.connection.alias)
    for row in rows.all().iterator():
        rows.filter(pk=row.pk).update(
            attribute_type=TYPE_MAP[row.attribute_type], arguments=convert_arguments(row.arguments)
        )


def backwards(apps, schema_editor):
    Parameter = apps.get_model("bunker", "Parameter")
    rows = Parameter.objects.using(schema_editor.connection.alias)
    names = set()
    reverse_types = {value: key for key, value in TYPE_MAP.items()}
    for row in rows.all().iterator():
        if len(row.name) > 100 or row.name in names:
            raise ValueError(
                "Legacy titles must be globally unique and at most 100 characters; restore the backup instead."
            )
        names.add(row.name)
    for row in rows.all().iterator():
        arguments = {
            field: (
                {"min_value": gap["min"], "max_value": gap["max"]}
                if gap["gap_type"] == "range"
                else {"choices": gap["args"]}
            )
            for field, gap in row.arguments.items()
        }
        rows.filter(pk=row.pk).update(attribute_type=reverse_types[row.attribute_type], arguments=arguments)


class Migration(migrations.Migration):
    dependencies = [("bunker", "0004_parameter_extra_param")]
    operations = [
        migrations.RunPython(validate_legacy, migrations.RunPython.noop),
        migrations.RenameField(model_name="parameter", old_name="title", new_name="name"),
        migrations.RenameField(model_name="parameter", old_name="column_type", new_name="attribute_type"),
        migrations.RenameField(model_name="parameter", old_name="extra_param", new_name="arguments"),
        migrations.AlterField(
            model_name="parameter", name="name", field=models.TextField(validators=[MaxLengthValidator(2000)])
        ),
        migrations.AlterField(
            model_name="parameter",
            name="attribute_type",
            field=models.CharField(max_length=32, choices=CHOICES, db_index=True),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="parameter", name="arguments", field=models.JSONField(default=dict, blank=True)
        ),
        migrations.AlterField(model_name="parameter", name="weight", field=models.PositiveIntegerField(default=1)),
        migrations.RemoveField(model_name="parameter", name="tags"),
        migrations.DeleteModel(name="Tag"),
        migrations.CreateModel(
            name="Scenario",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200, unique=True)),
                ("template", models.TextField(validators=[MaxLengthValidator(10000)])),
                ("arguments", models.JSONField(blank=True, default=dict)),
                ("weight", models.PositiveIntegerField(default=1)),
            ],
        ),
        migrations.AddConstraint(
            model_name="parameter",
            constraint=models.UniqueConstraint(
                fields=("attribute_type", "name"), name="bunker_parameter_type_name_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="parameter",
            constraint=models.CheckConstraint(
                check=models.Q(attribute_type__in=list(TYPE_MAP.values())), name="bunker_parameter_type_valid"
            ),
        ),
    ]
