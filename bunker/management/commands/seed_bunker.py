"""Load demo or custom bunker catalogs atomically and without deleting user rows."""

from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from bunker.models import Parameter
from bunker.utils.catalog import load_catalog


class Command(BaseCommand):
    help = "Загрузить демокаталог Бункера; повторный запуск не создаёт дублей."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "demo.json")
        parser.add_argument("--dry-run", action="store_true", help="Проверить и показать изменения без записи.")

    def handle(self, *args, **options) -> None:
        try:
            records = load_catalog(options["file"])
            counts = {"created": 0, "updated": 0, "unchanged": 0}
            with transaction.atomic():
                for record in records:
                    model = type(record)
                    key_fields = ("attribute_type", "name") if isinstance(record, Parameter) else ("name",)
                    key = {field: getattr(record, field) for field in key_fields}
                    defaults = {
                        field.name: getattr(record, field.name)
                        for field in model._meta.fields
                        if not field.primary_key and field.name not in key_fields
                    }
                    stored = model.objects.select_for_update().filter(**key).first()
                    status = (
                        "created"
                        if stored is None
                        else (
                            "unchanged"
                            if all(getattr(stored, name) == value for name, value in defaults.items())
                            else "updated"
                        )
                    )
                    if not options["dry_run"] and status != "unchanged":
                        model.objects.update_or_create(**key, defaults=defaults)
                    counts[status] += 1
        except (OSError, ValueError, ValidationError, DatabaseError, RecursionError) as exc:
            raise CommandError(f"Каталог не загружен: {exc}") from exc
        prefix = "dry-run: " if options["dry_run"] else ""
        self.stdout.write(self.style.SUCCESS(prefix + ", ".join(f"{key}={value}" for key, value in counts.items())))
