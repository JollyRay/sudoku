"""Standalone entry form for bunker pages."""

from django import forms

from bunker.utils.commands import text_value
from bunker.utils.exceptions import RoomError


class CatalogArgumentsField(forms.JSONField):
    """Keep invalid Unicode escaped when redisplaying rejected admin JSON input."""

    def prepare_value(self, value):
        return super().prepare_value(value).encode("utf-8", errors="backslashreplace").decode("utf-8")


class BunkerJoinForm(forms.Form):
    """Collect a display name and a room code without accessing game models."""

    nick = forms.CharField(
        label="Имя игрока",
        max_length=32,
        widget=forms.TextInput(attrs={"autocomplete": "nickname"}),
        error_messages={
            "required": "Введите имя игрока.",
            "max_length": "Имя должно содержать не более 32 символов.",
        },
    )
    code = forms.RegexField(
        label="Код лобби",
        regex=r"\A[A-Za-z0-9]{4,25}\Z",
        min_length=4,
        max_length=25,
        help_text="От 4 до 25 латинских букв или цифр.",
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "characters"}),
        error_messages={
            "required": "Введите код лобби.",
            "invalid": "Используйте от 4 до 25 латинских букв или цифр.",
            "min_length": "В коде должно быть не менее 4 символов.",
            "max_length": "В коде должно быть не более 25 символов.",
        },
    )

    def clean_code(self) -> str:
        """Keep room codes consistent regardless of the user's letter case."""
        return self.cleaned_data["code"].upper()

    def clean_nick(self) -> str:
        """Reject text that cannot be sent as UTF-8 to Channels or Redis."""
        try:
            return text_value(self.cleaned_data["nick"], 32)
        except RoomError as exc:
            raise forms.ValidationError(str(exc)) from exc
