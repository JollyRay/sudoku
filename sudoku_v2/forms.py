from typing import Any

from django import forms

from .storage import SudokuV2Storage


class JoinLobbyForm(forms.Form):
    username = forms.CharField(
        label="Имя",
        max_length=32,
    )
    room_name = forms.CharField(
        label="Название комнаты",
        max_length=32,
    )
    host_mode = forms.BooleanField(
        label="Режим хоста",
        required=False,
        widget=forms.CheckboxInput(attrs={"aria-describedby": "host-hint"}),
    )

    def __init__(self, *args: Any, host_token: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.host_token = host_token

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean() or {}
        username = cleaned_data.get("username")
        room_name = cleaned_data.get("room_name")

        if (
            username
            and room_name
            and SudokuV2Storage().is_username_taken(room_name, username, self.host_token)
        ):
            raise forms.ValidationError(
                "Это имя в комнате уже занято. Выберите другое.",
                code="duplicate_lobby_username",
            )

        return cleaned_data
