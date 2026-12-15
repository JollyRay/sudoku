"""Stable identifiers and Russian labels for character attributes."""

from django.db.models import TextChoices


class CharacterAttributeType(TextChoices):
    """Catalog types for generated characteristics and abilities."""

    LIVING_CREATURE = "living_creature", "Живое существо"
    PHYSIQUE = "physique", "Телосложение"
    TRAIT = "trait", "Черта характера"
    PROFESSION = "profession", "Профессия"
    HEALTH = "health", "Здоровье"
    ENTHUSIASM = "enthusiasm", "Увлечение"
    FEAR = "fear", "Страх"
    INVENTORY = "inventory", "Инвентарь"
    BACKPACK = "backpack", "Рюкзак"
    ADDITIONAL_INFORMATION = "additional_information", "Дополнительная информация"
    ABILITY = "ability", "Возможности"

    @classmethod
    def primary_types(cls) -> tuple:
        """The ten characteristics shown in the primary table."""
        return tuple(kind for kind in cls if kind != cls.ABILITY)
