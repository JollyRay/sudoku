"""Weighted catalogs of character attributes and shared scenarios."""

from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from django.db import models

from bunker.utils.enums import CharacterAttributeType
from bunker.utils.validators import (
    ATTRIBUTE_RESULT_LIMIT,
    ATTRIBUTE_TEMPLATE_LIMIT,
    SCENARIO_RESULT_LIMIT,
    SCENARIO_TEMPLATE_LIMIT,
    validate_template,
    validate_unicode,
)


def _validate_catalog_write(instance: models.Model, using: str | None, update_fields) -> None:
    """Validate the actual database result of a full or partial catalog save."""
    if update_fields is not None and not instance._state.adding:
        if not update_fields:
            return
        stored = type(instance).objects.using(using or instance._state.db).get(pk=instance.pk)
        for name in update_fields:
            field = instance._meta.get_field(name)
            setattr(stored, field.attname, getattr(instance, field.attname))
        stored.full_clean()
    else:
        instance.full_clean()


class Parameter(models.Model):
    """An attribute template with an explicit probability weight."""

    attribute_type = models.CharField(max_length=32, choices=CharacterAttributeType.choices, db_index=True)
    name = models.TextField(validators=[MaxLengthValidator(ATTRIBUTE_TEMPLATE_LIMIT)])
    arguments = models.JSONField(default=dict, blank=True)
    weight = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["attribute_type", "name"],
                name="bunker_parameter_type_name_unique",
            ),
            models.CheckConstraint(
                check=models.Q(attribute_type__in=CharacterAttributeType.values),
                name="bunker_parameter_type_valid",
            ),
        ]

    def clean(self) -> None:
        """Validate catalog input from admin forms, saves and data loading."""
        super().clean()
        try:
            validate_unicode(self.name)
        except ValidationError as exc:
            raise ValidationError({"name": exc.messages}) from exc
        try:
            validate_template(
                self.name,
                self.arguments,
                max_length=ATTRIBUTE_TEMPLATE_LIMIT,
                max_rendered_length=ATTRIBUTE_RESULT_LIMIT,
            )
        except ValidationError as exc:
            raise ValidationError({"arguments": exc.messages}) from exc

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None) -> None:
        """Reject invalid catalog data before writing it to the database."""
        update_fields = frozenset(update_fields) if update_fields is not None else None
        _validate_catalog_write(self, using, update_fields)
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    def __str__(self) -> str:
        return f"{self.get_attribute_type_display()}: {self.name} (вес {self.weight})"


class Scenario(models.Model):
    """A shared room scenario, rendered once when starting a round."""

    name = models.CharField(max_length=200, unique=True)
    template = models.TextField(validators=[MaxLengthValidator(SCENARIO_TEMPLATE_LIMIT)])
    arguments = models.JSONField(default=dict, blank=True)
    weight = models.PositiveIntegerField(default=1)

    def clean(self) -> None:
        """Validate the complete scenario before it can enter the catalog."""
        super().clean()
        try:
            validate_unicode(self.name)
        except ValidationError as exc:
            raise ValidationError({"name": exc.messages}) from exc
        try:
            validate_template(
                self.template,
                self.arguments,
                max_length=SCENARIO_TEMPLATE_LIMIT,
                max_rendered_length=SCENARIO_RESULT_LIMIT,
            )
        except ValidationError as exc:
            raise ValidationError({"arguments": exc.messages}) from exc

    def save(self, force_insert=False, force_update=False, using=None, update_fields=None) -> None:
        """Reject invalid catalog data before writing it to the database."""
        update_fields = frozenset(update_fields) if update_fields is not None else None
        _validate_catalog_write(self, using, update_fields)
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    def __str__(self) -> str:
        return self.name
