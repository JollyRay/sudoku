"""Install a playable catalog only when both catalog tables are empty."""

import json
from pathlib import Path

from django.db import migrations


def seed_empty_catalog(apps, schema_editor):
    alias = schema_editor.connection.alias
    Parameter = apps.get_model("bunker", "Parameter")
    Scenario = apps.get_model("bunker", "Scenario")
    parameters = Parameter.objects.using(alias)
    scenarios = Scenario.objects.using(alias)
    if parameters.exists() or scenarios.exists():
        return

    # Freeze the initial data independently of future seed_bunker imports.
    snapshot = Path(__file__).resolve().parents[1] / "data" / "0007_initial_catalog.json"
    catalog = json.loads(snapshot.read_text(encoding="utf-8"))
    parameters.bulk_create([Parameter(**row) for row in catalog["parameters"]])
    scenarios.bulk_create([Scenario(**row) for row in catalog["scenarios"]])


class Migration(migrations.Migration):
    dependencies = (("bunker", "0006_ability_type"),)

    # The catalog is editable. Rolling back must preserve the administrator's data.
    operations = (migrations.RunPython(seed_empty_catalog, migrations.RunPython.noop),)
