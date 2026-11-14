"""HTTP routes for isolated bunker tests."""

from django.urls import include, path

urlpatterns = [path("bunker/", include("bunker.urls"))]
