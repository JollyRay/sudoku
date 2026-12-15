import secrets

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from .forms import JoinLobbyForm


def join_lobby(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        host_token = request.session.get("sudoku_v2_host_token", "")
        form = JoinLobbyForm(request.POST, host_token=host_token)
        if form.is_valid():
            data = form.cleaned_data
            request.session["sudoku_v2_room"] = data["room_name"]
            request.session["sudoku_v2_username"] = data["username"]
            request.session["sudoku_v2_host_mode"] = data["host_mode"]
            if data["host_mode"] and not host_token:
                request.session["sudoku_v2_host_token"] = secrets.token_urlsafe(32)
            return redirect("sudoku_v2:lobby")
    else:
        form = JoinLobbyForm(
            initial={
                "username": request.session.get("sudoku_v2_username", ""),
            },
        )

    return render(
        request,
        "sudoku_v2/join.html",
        context={"form": form},
    )


def lobby(request: HttpRequest) -> HttpResponse:
    board_name = request.session.get("sudoku_v2_username")
    room = request.session.get("sudoku_v2_room")
    if not isinstance(board_name, str) or not board_name or not isinstance(room, str) or not room:
        return redirect("sudoku_v2:join")
    return render(
        request,
        "sudoku_v2/index.html",
        context={"bootstrap": {
            "username": board_name, "room": room,
        }},
    )
