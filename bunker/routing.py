from channels.security.websocket import AllowedHostsOriginValidator
from django.urls import re_path

from bunker.consumers import BunkerConsumer

websocket_urlpatterns = [
    re_path(
        route=r"ws/bunker/(?P<room_name>[A-Za-z0-9]{4,25})/$",
        view=AllowedHostsOriginValidator(BunkerConsumer.as_asgi()),
        name="bunker",
    ),
]
