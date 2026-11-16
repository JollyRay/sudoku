"""URL configuration for running Bunker independently of other games."""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="bunker_hub", permanent=False)),
    path("admin/", admin.site.urls),
    path("bunker/", include("bunker.urls")),
]
