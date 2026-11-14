"""Standalone entry form for bunker pages."""

from django import forms


class BunkerJoinForm(forms.Form):
    """Collect a display name and a room code without accessing game models."""

    nick = forms.CharField(
        label="Имя игрока",
        max_length=32,
        widget=forms.TextInput(attrs={"autocomplete": "nickname"}),
        error_messages={"required": "Введите имя игрока."},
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
