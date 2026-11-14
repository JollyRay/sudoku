"""Public bunker page routes."""

from django.urls import path

from bunker.views import BunkerCreateLobby, lobby

urlpatterns = [
    path("hub", BunkerCreateLobby.as_view(), name="bunker_hub"),
    path("lobby", lobby, name="bunker_lobby"),
]
