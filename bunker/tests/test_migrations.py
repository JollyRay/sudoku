"""Exercise fresh installs and the actual historical migration graph."""

import json
from importlib import import_module

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CatalogMigrationTests(TransactionTestCase):
    migrate_from = [("bunker", "0004_parameter_extra_param")]
    migrate_to = [("bunker", "0005_weighted_templates")]

    def setUp(self) -> None:
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        self.old_apps = executor.loader.project_state(self.migrate_from).apps

    def tearDown(self) -> None:
        # Invalid legacy fixtures must be removed before restoring the current graph.
        columns = {
            column.name
            for column in connection.introspection.get_table_description(connection.cursor(), "bunker_parameter")
        }
        if "title" in columns:
            self.old_apps.get_model("bunker", "Parameter").objects.all().delete()
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes("bunker"))
        super().tearDown()

    def test_existing_rows_keep_identity_weight_and_meaning(self) -> None:
        Old = self.old_apps.get_model("bunker", "Parameter")
        legacy = {"age": {"min_value": 18, "max_value": 70}, "job": {"choices": ["Врач", "Инженер"]}}
        first = Old.objects.create(
            title="{job}, возраст {age}", column_type="p", weight=9, extra_param=json.dumps(legacy)
        )
        second = Old.objects.create(title="Здоров", column_type="h", weight=0, extra_param=None)
        third = Old.objects.create(
            title="{age} лет", column_type="l", weight=2, extra_param={"age": {"min_value": 18, "max_value": 70}}
        )
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        New = executor.loader.project_state(self.migrate_to).apps.get_model("bunker", "Parameter")
        actual = New.objects.get(pk=first.pk)
        self.assertEqual((actual.name, actual.attribute_type, actual.weight), (first.title, "profession", 9))
        self.assertEqual(
            actual.arguments,
            {
                "age": {"gap_type": "range", "min": 18, "max": 70},
                "job": {"gap_type": "select", "args": ["Врач", "Инженер"]},
            },
        )
        self.assertEqual(New.objects.get(pk=second.pk).weight, 0)
        self.assertEqual(New.objects.get(pk=second.pk).arguments, {})
        self.assertEqual(New.objects.get(pk=third.pk).arguments["age"]["gap_type"], "range")
        self.assertNotIn("bunker_tag", connection.introspection.table_names())
        self.assertIn("bunker_scenario", connection.introspection.table_names())

    def test_invalid_legacy_data_fails_before_schema_or_row_changes(self) -> None:
        Old = self.old_apps.get_model("bunker", "Parameter")
        good = Old.objects.create(title="Врач", column_type="p", weight=9, extra_param=None)
        bad = Old.objects.create(title="{missing}", column_type="h", weight=1, extra_param={})
        with self.assertRaisesMessage(ValueError, str(bad.pk)):
            MigrationExecutor(connection).migrate(self.migrate_to)
        self.assertEqual(Old.objects.get(pk=good.pk).column_type, "p")
        self.assertIsNone(Old.objects.get(pk=good.pk).extra_param)
        self.assertIn("bunker_tag", connection.introspection.table_names())
        self.assertNotIn("bunker_scenario", connection.introspection.table_names())

    def test_clean_database_can_apply_full_chain(self) -> None:
        MigrationExecutor(connection).migrate([("bunker", None)])
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        New = executor.loader.project_state(self.migrate_to).apps.get_model("bunker", "Parameter")
        self.assertEqual(New.objects.count(), 0)
        self.assertEqual(
            {field.name for field in New._meta.fields}, {"id", "attribute_type", "name", "arguments", "weight"}
        )

    def test_all_legacy_types_have_the_correct_mapping(self) -> None:
        migration = import_module("bunker.migrations.0005_weighted_templates")
        self.assertEqual(
            migration.TYPE_MAP,
            {
                "l": "living_creature",
                "y": "physique",
                "t": "trait",
                "p": "profession",
                "h": "health",
                "e": "enthusiasm",
                "f": "fear",
                "i": "inventory",
                "b": "backpack",
                "a": "additional_information",
            },
        )
