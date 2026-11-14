"""Stable identifiers and Russian labels for character attributes."""

from django.db.models import TextChoices


class CharacterAttributeType(TextChoices):
    """The ten characteristics present in every generated character."""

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
