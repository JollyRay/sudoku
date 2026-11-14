"""WebSocket entry point reserved for the new bunker protocol."""

from channels.generic.websocket import AsyncWebsocketConsumer


class BunkerConsumer(AsyncWebsocketConsumer):
    """Reject gameplay connections until the new room service is available."""

    async def connect(self) -> None:
        """Close without joining groups, reading data or creating a room."""
        await self.close(code=1013)
