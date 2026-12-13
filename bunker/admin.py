from django.contrib import admin
from django.db import models

from bunker.forms import CatalogArgumentsField
from bunker.models import Parameter, Scenario


@admin.register(Parameter)
class ParameterAdmin(admin.ModelAdmin):
    """Manage attribute templates with model-backed JSON validation."""

    list_display = ("id", "attribute_type", "name", "weight")
    list_filter = ("attribute_type",)
    search_fields = ("name",)
    ordering = ("attribute_type", "id")
    formfield_overrides = {models.JSONField: {"form_class": CatalogArgumentsField}}


@admin.register(Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    """Manage the shared scenario catalog."""

    list_display = ("id", "name", "weight")
    search_fields = ("name", "template")
    ordering = ("id",)
    formfield_overrides = {models.JSONField: {"form_class": CatalogArgumentsField}}
