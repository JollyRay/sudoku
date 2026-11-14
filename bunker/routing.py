from django.urls import re_path

from bunker.consumers import BunkerConsumer

websocket_urlpatterns = [
    re_path(
        route=r"ws/bunker/(?P<room_name>\w+)/$",
        view=BunkerConsumer.as_asgi(),
        name="bunker",
    ),
]
