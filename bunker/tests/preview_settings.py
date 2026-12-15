"""Local skeleton preview with no persistent database or Redis access."""

from bunker.tests.settings import *  # noqa: F403

DEBUG = True
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = "bunker_preview_session"
