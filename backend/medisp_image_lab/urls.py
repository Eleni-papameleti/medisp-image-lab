from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/ml/", include("ml.urls")),
    path("api/", include("image_api.urls")),
]
