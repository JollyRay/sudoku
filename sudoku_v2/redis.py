from functools import lru_cache
from urllib.parse import urlparse

from common.redis import RedisClient, RedisConfig

_ROOM_HELPERS = """
    local prefix = ARGV[1]
    local function clear_empty_room()
        if #redis.call('keys', prefix .. ':presence:*') > 0 then return false end
        for _, key in ipairs(redis.call('keys', prefix .. ':*')) do
            redis.call('del', key)
        end
        return true
    end
"""


class SudokuV2Redis(RedisClient):
    async def acquire_room_presence(
        self, prefix: str, key: str, token: str, expiry: int, epoch: str,
        *, username: str, host_token: str, request_host: bool,
    ) -> bool:
        """Start/join a room atomically, discarding abandoned data before its first lease."""
        script = _ROOM_HELPERS + """
            if redis.call('exists', KEYS[1]) == 1 then return 0 end
            local host = prefix .. ':host'
            local username, host_token, request_host = ARGV[5], ARGV[6], ARGV[7]
            if clear_empty_room() then
                redis.call('set', prefix .. ':epoch', ARGV[4])
                if request_host == '1' and host_token ~= '' then
                    redis.call('hset', host, 'name', username, 'token', host_token)
                end
            elseif redis.call('hget', host, 'name') == username
                and redis.call('hget', host, 'token') ~= host_token then
                return 0
            end
            redis.call('set', KEYS[1], ARGV[2], 'EX', ARGV[3])
            return 1
        """
        return bool(await self._redis_client.eval(
            script, 1, key, prefix, token, expiry, epoch, username, host_token, int(request_host),
        ))

    async def release_room_presence(self, prefix: str, key: str, token: str) -> bool:
        """Release only this lease; last departure removes only this room's keys."""
        script = _ROOM_HELPERS + """
            local current = redis.call('get', KEYS[1])
            if current and current ~= ARGV[2] then return 0 end
            if current then redis.call('del', KEYS[1]) end
            clear_empty_room()
            return current and 1 or 0
        """
        return bool(await self._redis_client.eval(script, 1, key, prefix, token))

    def room_username_taken_sync(self, prefix: str, key: str, username: str, host_token: str) -> bool:
        with self._create_connection_sync() as client:
            if client.exists(key):
                return True
            host = client.hgetall(f"{prefix}:host")
            return (host.get("name") == username and host.get("token") != host_token
                    and bool(client.keys(f"{prefix}:presence:*")))


@lru_cache(maxsize=1)
def configured_redis(url: str) -> SudokuV2Redis:
    parsed = urlparse(url)
    # Isolate the preview connection from the application's singleton.
    client = object.__new__(SudokuV2Redis)
    RedisClient.__init__(client, RedisConfig(
        host=parsed.hostname, port=parsed.port or 6379,
        db=int(parsed.path.lstrip('/')), password=parsed.password,
    ))
    return client
