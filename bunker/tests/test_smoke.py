"""Checks for the replacement skeleton and non-destructive startup."""

import importlib
from unittest.mock import patch
from uuid import UUID

from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.apps import apps
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse


class LobbyPageTests(TestCase):
    """Check that bunker pages work independently of the other games."""

    def test_hub_renders(self) -> None:
        response = self.client.get(reverse("bunker_hub"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Войти в лобби")
        self.assertNotContains(response, "bunkerWebsocket.js")

    def test_lobby_requires_session(self) -> None:
        self.assertRedirects(self.client.get(reverse("bunker_lobby")), reverse("bunker_hub"))

    def test_legacy_nick_cookie_does_not_grant_access(self) -> None:
        self.client.cookies["nick"] = "old-host"
        session = self.client.session
        session["room_code"] = "ABCD"
        session.save()
        self.assertRedirects(self.client.get(reverse("bunker_lobby")), reverse("bunker_hub"))

    def test_join_uses_bunker_session_and_renders_lobby(self) -> None:
        session = self.client.session
        session["room_code"] = "OTHERGAME"
        session.save()
        response = self.client.post(reverse("bunker_hub"), {"nick": "  Игрок  ", "code": "abcd"})
        self.assertRedirects(response, reverse("bunker_lobby"))
        session = self.client.session
        self.assertEqual(session["bunker_nick"], "Игрок")
        self.assertEqual(session["bunker_room_code"], "ABCD")
        self.assertEqual(session["room_code"], "OTHERGAME")
        UUID(session["bunker_player_id"])
        self.assertNotIn("nick", response.cookies)
        lobby = self.client.get(reverse("bunker_lobby"))
        for text in ("Игрок", "ABCD", "Сценарий", "Мои характеристики", "Общая таблица"):
            self.assertContains(lobby, text)
        self.assertNotContains(lobby, "bunkerWebsocket.js")
        self.assertNotContains(lobby, "initLobbyBtn")

    def test_invalid_join_does_not_create_membership(self) -> None:
        for code in ("abc", "abcd/ef", "комната", "a" * 26):
            with self.subTest(code=code):
                response = self.client.post(reverse("bunker_hub"), {"nick": "Игрок", "code": code})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertNotIn("bunker_player_id", self.client.session)

    def test_join_requires_csrf(self) -> None:
        response = Client(enforce_csrf_checks=True).post(reverse("bunker_hub"), {"nick": "Игрок", "code": "ABCD"})
        self.assertEqual(response.status_code, 403)

    def test_test_environment_does_not_load_other_games(self) -> None:
        self.assertFalse(apps.is_installed("game"))
        self.assertFalse(apps.is_installed("voice"))


class StartupTests(SimpleTestCase):
    """Prevent import-time connections and accidental Redis data removal."""

    def test_redis_constructor_never_flushes_database(self) -> None:
        from common.dataclass.singleton import Singleton
        from common.redis import RedisClient

        with (
            patch.dict(Singleton._instances, {}, clear=True),
            patch("common.redis.Redis") as async_redis,
            patch("common.redis.SyncRedis") as sync_redis,
        ):
            client = RedisClient()
            self.assertIs(client._redis_client, async_redis.return_value)
            sync_redis.return_value.flushdb.assert_not_called()
            sync_redis.assert_not_called()
            async_redis.return_value.flushdb.assert_not_called()

    def test_importing_bunker_routing_does_not_create_redis_client(self) -> None:
        with patch("redis.Redis") as sync_redis, patch("redis.asyncio.Redis") as async_redis:
            consumers = importlib.import_module("bunker.consumers")
            importlib.reload(consumers)
            routing = importlib.import_module("bunker.routing")
            importlib.reload(routing)
            self.assertEqual(len(routing.websocket_urlpatterns), 1)
            sync_redis.assert_not_called()
            async_redis.assert_not_called()

    async def test_websocket_rejects_anonymous_connections_without_side_effects(self) -> None:
        from bunker.routing import websocket_urlpatterns

        communicator = WebsocketCommunicator(
            URLRouter(websocket_urlpatterns), "/ws/bunker/ABCD/", headers=[(b"origin", b"http://testserver")]
        )
        try:
            connected, code = await communicator.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4403)
        finally:
            await communicator.disconnect()
