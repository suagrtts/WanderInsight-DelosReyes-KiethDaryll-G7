from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from heritage.views import landing_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("heritage/", include("heritage.urls")),
    path("", landing_view, name="landing"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # Serve session-uploaded media on single-dyno free hosting (persistent cloud storage noted as Future Work).
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]

handler403 = "wanderinsight.views.custom_403"
handler404 = "wanderinsight.views.custom_404"
handler500 = "wanderinsight.views.custom_500"
