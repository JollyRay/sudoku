"""Optional standalone Bunker settings, without other games' startup side effects."""

import os

from sudoku.settings import *  # noqa: F403
from sudoku.settings import BASE_DIR, INSTALLED_APPS

INSTALLED_APPS = [app for app in INSTALLED_APPS if not app.startswith(("game.", "voice."))]
ROOT_URLCONF = "bunker.standalone_urls"
ASGI_APPLICATION = "bunker.asgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("BUNKER_DATABASE", str(BASE_DIR / "bunker.sqlite3")),
    }
}
DEBUG = os.getenv("BUNKER_DEBUG", "False") == "True"
ALLOWED_HOSTS = os.getenv("BUNKER_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS if host != "*"]
LANGUAGE_CODE = "ru-ru"
STATIC_URL = "/static/"
BUNKER_REDIS_URL = os.getenv("BUNKER_REDIS_URL", "redis://127.0.0.1:6379/2")
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [os.getenv("BUNKER_CHANNEL_REDIS_URL", "redis://127.0.0.1:6379/0")],
            "prefix": "bunker-channels",
        },
    }
}
