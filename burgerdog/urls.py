from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from menu.views import catalog

from .health import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("salud/", health, name="health"),
    path("", catalog, name="home"),
    path("cuenta/", include("accounts.urls")),
    path("menu/", include("menu.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
