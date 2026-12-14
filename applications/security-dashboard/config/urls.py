from django.conf import settings
from django.contrib import admin
from django.urls import include, path

prefix = f"{settings.URL_PREFIX}/" if settings.URL_PREFIX else ""

urlpatterns = [
    path(f"{prefix}admin/", admin.site.urls),
    path(prefix, include("scanner.urls")),
]
