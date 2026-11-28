"""URL patterns for the Machine Learning API."""

from django.urls import path

from .views import (
    csv_import_view,
    csv_preview_view,
    dataset_detail_view,
    dataset_list_view,
)

urlpatterns = [
    path("csv/preview/", csv_preview_view, name="csv_preview"),
    path("csv/import/", csv_import_view, name="csv_import"),
    path("datasets/", dataset_list_view, name="dataset_list"),
    path("datasets/<int:dataset_id>/", dataset_detail_view, name="dataset_detail"),
]
