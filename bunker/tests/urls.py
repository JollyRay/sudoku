"""HTTP routes for isolated bunker tests."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [path("bunker/", include("bunker.urls")), path("admin/", admin.site.urls)]
