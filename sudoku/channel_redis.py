import asyncio
from collections.abc import Iterable

from redis.asyncio import Connection


class ChannelRedisConnection(Connection):
    """Keep cancellation of a Channels receiver from getting lost during a write."""

    async def send_packed_command(
        self, command: bytes | str | Iterable[bytes], check_health: bool = True,
    ) -> None:
        # On Python 3.11, wait_for can return the completed write even if
        # Channels cancelled the receiver during that same event-loop turn.
        task = asyncio.current_task()
        cancelling = task.cancelling() if task else 0
        await super().send_packed_command(command, check_health=check_health)
        if task and task.cancelling() > cancelling:
            # The command is on the wire. Discard its unread reply before
            # returning the connection to the pool, just as redis-py does.
            await self.disconnect(nowait=True)
            raise asyncio.CancelledError
