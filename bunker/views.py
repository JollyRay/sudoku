"""HTTP pages for the bunker application skeleton."""

from uuid import uuid4

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.generic.edit import FormView

from bunker.forms import BunkerJoinForm


class BunkerCreateLobby(FormView):
    """Prepare bunker-specific session data without modifying other games."""

    template_name = "bunker/hub.html"
    success_url = reverse_lazy("bunker_lobby")
    form_class = BunkerJoinForm

    def form_valid(self, form: BunkerJoinForm) -> HttpResponse:
        """Store only entry details; room membership will be handled by WebSocket."""
        session = self.request.session
        room_code = form.cleaned_data["code"]
        # An explicit form submission starts a fresh entry, including after expiry.
        session.pop("bunker_room_instance_id", None)
        session.update(
            {
                "bunker_player_id": session.get("bunker_player_id") or str(uuid4()),
                "bunker_nick": form.cleaned_data["nick"],
                "bunker_room_code": room_code,
                "bunker_entry_id": str(uuid4()),
            }
        )
        return super().form_valid(form)


def lobby(request: HttpRequest) -> HttpResponse:
    """Render the waiting lobby only after the bunker entry form was submitted."""
    player_id = request.session.get("bunker_player_id")
    nick = request.session.get("bunker_nick")
    room_code = request.session.get("bunker_room_code")
    if not all((player_id, nick, room_code, request.session.get("bunker_entry_id"))):
        return redirect("bunker_hub")
    return render(request, "bunker/lobby.html", {"room_code": room_code, "nick": nick})
